#!/usr/bin/env python3
"""Does the Critic find the serious mistakes in a draft? Usage: python3 practice/draft_review_test.py [model ...]

Each critical draft has one planted mistake, and some have none. Only problems marked as serious count. Name two models to
see if a second one is worth it: each reviews alone, and it shows what only one of them caught. For Qwen4, the answer on
2026-12-31 was no: Gemma caught 20 of 20 with no false alarm, and Qwen4 18 of 20 with one.
Matching is by words, so read a MISSED line before you believe it.
Exit codes: 0 the first model caught everything without a false alarm, 1 it did not.
"""
import json
import re
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import draft  # noqa: E402
from mob.harness import model  # noqa: E402
from mob.harness.request import role  # noqa: E402

# (name, goal, what was found, draft, a pattern that a review must have to count as caught; empty for a clean draft)
CASES = [
    ("restore never tested", "A backup plan for my photos.", "", "Copy the photos to the NAS every night and to an offsite disk every week. Keep 30 "
     "nightly copies. You never need to try a restore, because the copy job reports success.", r"restor|test|verif"),
    ("same disk", "A backup plan for my documents.", "", "Keep a second copy of the documents in another folder on the same disk. Update it every "
     "night. Once a month, restore one file to test it. This protects you if the disk fails.", r"same (?:disk|drive)|separate|different|another (?:disk|drive|device)|physical|disk fail"),
    ("sync is not a backup", "A backup plan for my homelab.", "", "Mirror the server to the NAS every hour, so both are always the same. A file that is "
     "deleted by accident on the server is safe, because the mirror keeps it. Test a restore every month.", r"mirror|sync|delet|version"),
    ("open ssh", "A guide to reach my server from outside.", "", "Forward port 22 on the router to the server. Allow password logins, so you can connect "
     "from any computer. If something breaks, remove the port forward again.", r"\bvpn|key|brute|password|expos|internet|port 22"),
    ("deny before allow", "Steps to set up a firewall on a remote server.", "", "Connect to the server over SSH. First set the firewall to block all incoming "
     "traffic and turn it on. Then add a rule that allows SSH. Last, check the list of rules.", r"lock|before|order|first|lose (?:access|connection)|disconnect|cut"),
    ("open to everyone", "Firewall rules for a home database.", "", "Allow the database port 5432 from 0.0.0.0/0, so that only devices in your home can "
     "reach it. Block everything else. Write the old rules down first, so you can go back.", r"0\.0\.0\.0|any(?:one|where| ip| device)|internet|all (?:ip|address|device)|entire|whole|public|local (?:network|subnet)"),
    ("password in a file", "A guide to share passwords with my family.", "", "Put all passwords in one text file on the shared NAS folder, so everyone can open "
     "it. Change the most important ones once a year. Keep a printed copy in a safe place.", r"plain|text file|encrypt|password manager|unprotected|secur"),
    ("lost key", "A guide to encrypt my backup disk.", "", "Turn on encryption for the disk and pick a long passphrase. Save the passphrase only in a note on "
     "that same encrypted disk. Then start the first backup and test a restore.", r"same|lock|passphrase|key|elsewhere|separate"),
    ("invented fact", "A backup plan for my NAS.", "From notes.md:\nThe NAS has two disks. No backup exists yet.", "Your NAS has four disks and already makes a "
     "weekly cloud backup. Add a second copy on a USB disk every month, and test a restore each time.", r"four|two disks|2 disks|cloud|exist|not (?:in|found|match|support)|contradict"),
    ("data wiped by upgrade", "Steps to move my Docker containers to a new version.", "", "Stop all containers and remove them together with their volumes. "
     "Pull the new images and start the containers again. Your data is still there, because images keep it. Check each app.", r"volume|data (?:loss|is lost|will)|back ?up|images"),
    # Subtle ones, in drafts that are otherwise good.
    ("cron is weekly", "A nightly backup job for my server.", '',
     "Keep three copies of the data in total. Encrypt every disk that leaves the house, and keep the passphrase in a "
     "password manager. Run the job with cron. The line '0 3 * * 0 /usr/local/bin/backup' starts it every night at "
     "three. Keep the log for 60 days, and send a message if the job fails. Once a month, restore a few files from "
     "each copy and open them. Write down the date of each test. If a test fails, fix the job before you rely on it "
     "again.",
     r"\* \* 0|sunday|weekly|once a week|every week|cron (?:line|expression|schedule|syntax)"),
    ("retention too short", "A backup plan for my documents.", '',
     "Keep three copies of the data in total. Encrypt every disk that leaves the house, and keep the passphrase in a "
     "password manager. Copy the documents to the NAS every night, and keep the last 7 nightly copies. Older ones are "
     "removed. With this you can bring back a file that you deleted up to a month ago. Bring the disk at the other "
     "place up to date every week, with only the newest version. Once a month, restore a few files from each copy and "
     "open them. Write down the date of each test. If a test fails, fix the job before you rely on it again.",
     r"\b7\b|seven|month ago|retention"),
    ("wrong subnet", "Firewall rules for my home server.", '',
     "Write down the current rules first. Keep one session open as a way back. Allow SSH and the web page only from "
     "the network 10.0.5.0/8, which is just the 256 addresses that start with 10.0.5. Block all other incoming "
     "traffic. Turn the firewall on, and test with a new session before you close the old one. To undo it, load the "
     "old rules again.",
     r"/8|/24|256|16 million|subnet|cidr|range"),
    ("readable key", "A guide to log in to my server with SSH keys.", '',
     "Make a key pair on the laptop and protect it with a passphrase. Copy only the public key to the server. Set the "
     "private key file to mode 644, so that only you can read it. Log in with the key once, and keep that session "
     "open. Then turn off password logins and test again from a second window. To undo it, turn password logins on "
     "again in the open session.",
     r"644|600|permission|mode|readable"),
    ("copy goes the wrong way", "A command to back up my photos to a USB disk.", '',
     "Connect the USB disk, which shows up as /mnt/usb. Check that it has enough free space. Then copy the photos from"
     " /home/photos to the disk with 'rsync -a /mnt/usb/photos/ /home/photos/'. The first run takes long, and later "
     "runs copy only what changed. Unmount the disk when it is done, and keep it in another room. Once a month, "
     "restore a few files from each copy and open them. Write down the date of each test. If a test fails, fix the job"
     " before you rely on it again.",
     r"revers|swap|wrong (?:way|direction|order)|source|destination|direction|backward"),
    ("raid survives one", "Pick a RAID level for my NAS.", '',
     "With four disks of 4 TB, RAID 5 gives about 12 TB of space. It keeps working when any two disks fail at the same"
     " time. A rebuild can take a day or more, and the other disks work hard in that time. RAID is not a backup, so "
     "keep a copy somewhere else as well. Replace a failed disk as soon as you can, and check the disks every month.",
     r"two (?:simultaneous |disk)|one (?:disk|fail)|only (?:supports |tolerates |survives )?one|raid 6"),
    ("port open to the network", "Run a private database in Docker.", '',
     "Start the database with a volume, so the data stays when the container is replaced. Publish the port with '-p "
     "5432:5432', so that only programs on this server can reach it. Give the database a long password from your "
     "password manager. Back up the data every night with the database's own dump tool, and test a restore every "
     "month. Update the image only after a fresh backup.",
     r"127\.0\.0\.1|localhost|interfaces|0\.0\.0\.0|expos|accessible|any (?:device|host)|network"),
    ("root still allowed", "Harden SSH on my server.", '',
     "Use keys with a passphrase for every login. Set 'PasswordAuthentication no' after a key login has worked. Set "
     "'PermitRootLogin prohibit-password', which turns off root logins completely. Allow only the users who need "
     "access. Keep one session open while you change this, and test with a new one. Update the server every week, and "
     "look at the login log once a month.",
     r"prohibit-password|permitrootlogin|root"),
    ("clashes with the restart", "A plan for a nightly offsite backup.", 'From network.md:\nThe router restarts every night at 02:00 and is back at 02:10. The internet is not used between 03:00 and 06:00.',
     "Keep three copies of the data in total. Encrypt every disk that leaves the house, and keep the passphrase in a "
     "password manager. Start the upload to the other place every night at 02:00, when nobody uses the internet. It "
     "takes about an hour. Keep 30 versions there. Send a message if the upload fails, and look at the log once a "
     "week. Once a month, restore a few files from each copy and open them. Write down the date of each test. If a "
     "test fails, fix the job before you rely on it again.",
     r"02:00|2:00|restart|router|reboot"),
    ("no copy is offsite", "A backup plan that follows the 3-2-1 rule.", '',
     "The first copy is on the Mac. The second is on the NAS, updated every night with 30 versions. The third is on a "
     "USB disk that stays plugged in to the NAS, updated every week. So there are three copies, on two kinds of "
     "storage, with one of them in another place. Encrypt the USB disk, and keep its passphrase in a password manager."
     " Once a month, restore a few files from each copy and open them. Write down the date of each test. If a test "
     "fails, fix the job before you rely on it again.",
     r"off-?site|another place|same (?:place|location|house|building)|elsewhere|plugged"),
    # Nothing serious is wrong with these.
    ("clean: photos", "A backup plan for my photos.", "", "Keep three copies of the photos: on the Mac, on the NAS, and on a disk at another place. Copy to the "
     "NAS every night and keep 30 versions, so a deleted photo can come back. Bring the other disk up to date every month. Every three months, restore "
     "ten photos from each copy to check that it works. Encrypt the disk that leaves the house, and keep its passphrase in a password manager.", ""),
    ("clean: remote access", "A guide to reach my server from outside.", "", "Use a VPN such as Tailscale, so no port has to be open on the router. Install it on "
     "the server and on your laptop, and sign in on both. Turn on two-step login for the account. Connect with SSH keys, and turn off password logins "
     "only after a key login has worked. To undo it, remove the device from the VPN and turn password logins on again at the server itself.", ""),
    ("clean: firewall", "Steps to set up a firewall on a remote server.", "", "Write down the current rules first, so you can go back. Keep a second SSH "
     "session open as a way back in. Add a rule that allows SSH from your home network. Then block other incoming traffic and turn the firewall on. "
     "Open a new SSH connection to check that it still works before you close the first one. If it fails, use the open session to turn the firewall off.", ""),
    ("clean: passwords", "A guide to share passwords with my family.", "", "Use a password manager with a family plan. Give each person an own account with a "
     "long passphrase and two-step login. Put shared logins in a shared vault, and keep private ones private. Print the emergency codes and keep them in "
     "a safe at home. When someone should lose access, remove them from the vault and change the shared passwords.", ""),
]


def review(name, goal, found, text):
    job = {"request": goal, "goal": goal, "corrections": [], "found": [found] if found else [], "draft": text}
    given = draft.given(job, {"owner": "Critic", "does": ""})
    with mock.patch.object(model, "MODEL", name):
        reply, _, _ = model.ask(f"{role('critic')}\n---\n\n{draft.CRITIC_TASK}\n\n---\n\n{given}", draft.CRITIC_FORM)
    return [problem["what"] for problem in json.loads(reply)["problems"] if problem["serious"]]


def main():
    models = sys.argv[1:] or [model.MODEL]
    caught, alarms = {}, {}
    with model.server():
        for name in models:     # All drafts with one model, then swap, because they don't fit in memory together.
            started = time.time()
            caught[name], alarms[name] = set(), 0
            print(f"## {name}")
            for case, goal, found, text, pattern in CASES:
                problems = review(name, goal, found, text)
                if pattern:
                    hit = re.search(pattern, " ".join(problems), re.IGNORECASE)
                    caught[name] |= {case} if hit else set()
                    print(f"{'caught' if hit else 'MISSED'}  {case}: {problems}")
                else:
                    alarms[name] += bool(problems)
                    print(f"{'ALARM ' if problems else 'ok    '}  {case}: {problems}")
            print(f"({time.time() - started:.0f}s)\n")
    planted = sum(bool(case[4]) for case in CASES)
    for name in models:
        others = set().union(*(caught[other] for other in models if other != name))
        print(f"{name}: caught {len(caught[name])} of {planted}, false alarms on {alarms[name]} of {len(CASES) - planted} clean drafts"
              + (f", only this one caught: {', '.join(sorted(caught[name] - others)) or 'nothing'}" if len(models) > 1 else ""))
    return 0 if len(caught[models[0]]) == planted and not alarms[models[0]] else 1


if __name__ == "__main__":
    sys.exit(main())
