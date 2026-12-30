# Mac check-up

1. **What can it do?** Report this Mac's free disk space, memory, and how long it has been on.
2. **What may it touch?** Nothing. It only looks, and it cannot change, delete, restart, or install anything.
3. **Which tools does it use?** `sysctl` and `memory_pressure`, which come with macOS, and Python's own disk check.
4. **How do we know it worked?** Code compares every number with the readings, then the Critic checks each line.
