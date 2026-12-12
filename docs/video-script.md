# Three-minute video: save and return

The rules ask for one video that shows memory being saved, the user coming back, and the product
continuing from what it remembered. Everything below works today without an LLM key. Record the
terminal at a large font size, in one take or a few short ones.

## Before recording

```bash
cd security-valley
set -a; source .env; set +a                         # GENIFFY_API_KEY must be set
export SECURITYVALLEY_WORKSPACE=video
securityvalley memory forget -t http://172.17.0.1:5001 --yes   # start clean
```

Open a second terminal for the shop. Open geniffy.com/app in a browser tab.

## 0:00 to 0:25 · The problem

Say: "Small teams test every release, and every test starts from zero. The scanner forgets that
a bug was fixed, so when it comes back it is just another finding. Security Valley remembers."

## 0:25 to 1:05 · Save

Second terminal: `python demo/shop.py --release 1 --host 172.17.0.1`

First terminal: run a scan (`securityvalley scan -t http://172.17.0.1:5001 -n`) if a model is set up.
If not, open the showcase site and assess release 1 there, and say that scripted probes stand in
for the agent in the showcase. Then:

```bash
securityvalley memory show -t http://172.17.0.1:5001
securityvalley memory decide -t http://172.17.0.1:5001 "Order 2 belongs to the test account, keep reporting it."
```

Say: "Each finding is saved to Geniffy with a proof that can be replayed, in a space for this
asset only."

Show the space in the Geniffy tab.

## 1:05 to 1:30 · Return

Close the terminal and open a new one: a new session, nothing in memory locally.
Stop the shop and start `python demo/shop.py --release 2 --host 172.17.0.1`, the release that fixes the search bug.

```bash
securityvalley memory brief -t http://172.17.0.1:5001
```

Say: "New session. Before doing anything, it reads back what it knew about this asset."

## 1:30 to 2:20 · Retrieve and continue

```bash
securityvalley retest -t http://172.17.0.1:5001       # release 2: the injection is fixed
```

Stop the shop, start `python demo/shop.py --release 3 --host 172.17.0.1`, then:

```bash
securityvalley retest -t http://172.17.0.1:5001       # release 3: regressed
securityvalley memory history -t http://172.17.0.1:5001 <finding id>
```

Say: "It replays the remembered proof. No model is needed for this. The bug that was fixed in
release 2 is back in release 3, and it is reported as a regression, not as something new."

## 2:20 to 2:50 · Without memory, and control

Show the same release with memory off (`securityvalley scan --no-memory`, or Use memory off on
the showcase): 15 requests and no idea anything regressed, against 2 with memory.

```bash
securityvalley memory correct -t http://172.17.0.1:5001 <id> "..."
securityvalley memory forget -t http://172.17.0.1:5001 --yes
```

Say: "Users can correct anything, export it, or erase it."

## 2:50 to 3:00 · Close

Say: "Security Valley: a pentest CLI that remembers. Built on Geniffy, built with Geniffy."
