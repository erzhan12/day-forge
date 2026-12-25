# 0137 — WHOOP refresh lock outlasts token saving

- [x] Reproduce the race on independent SQLite connections
- [x] Size the lock for the slowest save and keep the shorter wait
- [x] Test the worst-case save and the lock budget
- [x] Update the rules and the busy timeout comments
- [x] `make check` and `make frontend-build`
