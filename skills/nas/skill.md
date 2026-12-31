# NAS

**BLUF:** Tells you how much space is left on your NAS. It never opens a file there, and never changes anything.

## Short version

- **Does:** reports the free space, or says that the NAS is not connected
- **Touches:** nothing; it only asks macOS for the size of the one drive named in `nas.txt`
- **Uses:** Python's own disk check, on a drive that you connected in Finder. It has no password
- **Checked by:** simple answers are copied by code. For the rest, code checks every number and the Critic checks each line
