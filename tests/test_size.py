"""Which requests are big? A fixed list, so the answer is the same every time. No model is used."""
import unittest

from mob.domain import size

SMALL = """what is a backup?
how much disk space is left?
how do I delete a file?
how do I copy and delete files in bash?
what does chmod do?
which files mention backups and the NAS?
where is backup.md?
is my disk big enough for 300 GB of photos?
explain how tailscale works
explain what a firewall does
explain RAID 5 vs RAID 6
write a python function that adds two numbers
write a python function that says hello to a name
write a detailed 500 word story about a lighthouse
give me 3 name ideas for a black cat
fix this sentence: me and him goes to the store
change the tone to be friendlier
make it shorter
update me on my disk
move on
thanks, that's great
check everything again
check the disk and the memory
what is RAID, and how is my memory?
what does HANDOFF.md say about slices?
should I update macOS?
did you delete the file?
can I restart my Mac safely?
what's the best way to set up backups?
why is my Mac slow?
draft a merge request for this branch
create a haiku about docker
can you explain how to delete a folder?
send an email to my boss
tell me about passwords
is it safe to install Docker?
what's the plan for today?
what can you do?""".split("\n")

BIG = {  # request: (words the reason must have, firm)
    "write me a full backup plan for my homelab": ("writes something long, and it touches backups", True),
    "write an essay about my homelab": ("writes something long", False),
    "please draft a guide to tailscale": ("writes something long", False),
    "can you put together a report on my network?": ("writes something long", False),
    "delete my downloads folder": ("changes something", True),
    "Can you please restart the NAS?": ("changes something", True),
    "fix my NAS": ("changes something", True),
    "install docker on the NAS": ("changes something, and it touches Docker", True),
    "open port 22. Then update the firewall config": ("touches the firewall", True),
    "how much disk is left, and delete the old logs": ("changes something", True),
    "check my disk and clean up my downloads": ("changes something", True),
    "move all my photos to the NAS": ("changes something", True),
    "I want you to rename notes.txt": ("changes something", True),
    "summarize all my docs": ("covers many files", False),
    "read every file in homelab and tell me what's old": ("covers many files", False),
    "explain everything about kubernetes": ("long explanation", False),
    "give me a deep dive on ZFS": ("long explanation", False),
    "organize my tax receipts": ("touches money", True),
}


class SizeTest(unittest.TestCase):
    def test_small_questions_are_answered_right_away(self):
        for request in SMALL:
            with self.subTest(request=request):
                self.assertEqual(size.judge(request).reasons, [])

    def test_big_jobs_are_spotted(self):
        for request, (reason, firm) in BIG.items():
            with self.subTest(request=request):
                self.assertIn(reason, size.message(size.judge(request)) if size.judge(request).reasons else "small")
                self.assertEqual(size.judge(request).firm, firm)

    def test_just_answer_skips_the_plan_but_never_for_a_change(self):
        for request, (_, firm) in BIG.items():
            for typed in (f"just answer: {request}", f"{request}, just answer"):
                with self.subTest(typed=typed):
                    self.assertEqual([part.rstrip(".?") for part in size.wished(typed)], [request.rstrip(".?"), "answer"])
                    self.assertEqual(bool(size.judge(*size.wished(typed)).reasons), firm)

    def test_the_message_says_what_it_cannot_do_yet(self):
        self.assertIn("can't make plans or change things yet", size.message(size.judge("delete my downloads folder")))
        self.assertIn("can't make plans yet", size.message(size.judge("write an essay about cats")))

    def test_plan_makes_anything_big(self):
        self.assertEqual(size.wished("/plan what is RAID?"), ("what is RAID?", "plan"))
        self.assertEqual(size.judge("what is RAID?", "plan").reasons, ["you asked for a plan"])
        self.assertEqual(size.wished("what is the plan?"), ("what is the plan?", ""))


if __name__ == "__main__":
    unittest.main()
