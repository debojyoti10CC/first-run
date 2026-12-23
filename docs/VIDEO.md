# Video script, 2 to 3 minutes

Record real runs only. If a cloud run takes minutes, cut the wait and say so on screen ("3 minutes cut").

| Time | Show | Say |
|---|---|---|
| 0:00 | A README, then `command not found` | You found a project you like. You follow the guide. It breaks. Is it you, your laptop or the guide? Most people just leave. |
| 0:15 | Terminal: `python -m first_run check owner/repo` | First Run joins like a newcomer. It reads the guide and does exactly what it says. |
| 0:30 | GitHub Actions, the job starting | None of this runs on my laptop. It's a throwaway machine with no passwords or keys on it. |
| 0:45 | Round 1 in the report | It failed. So it starts over, clean, and tries again, then on a different machine. Now we know it wasn't a fluke. |
| 1:05 | The verdict line | Code makes this call, not the AI. If it can't tell, it says unclear. |
| 1:20 | The fix and the clean restart | The AI suggests the smallest edit. Then we start from zero with the edited guide. Proven or not proven, nothing in between. |
| 1:40 | `approve`, typing the repo name | Nothing gets sent. I read it, I approve it, and it writes a draft on my computer. |
| 1:55 | Future AGI trace of the same run | Every step is traced in Future AGI. |
| 2:10 | The eval that scored 0, then the fixed run | This eval caught the AI making up a cause. Our own check had missed it. Here's the fix, and the run after it. |
| 2:30 | Results table, misses included | On 26 real repos the whole agent got 12 right. Nearly all the rest came out unclear, and it missed one real mistake. It blamed one good project, and we fixed why. Calling every failure a docs bug gets more right, but blames 5 good projects. |
| 2:45 | Repo link | It's called First Run. |

The free Groq plan allows 200,000 tokens a day. The runs we logged used about 2,000 to 15,000 each, and a used-up limit takes hours to refill. Don't run big tests the
day before recording or the live final.

Before recording: hide `.env`, other tabs, notifications and the account menu.
