# Sterling Curve · a solo VaR review

**[Download Pilot.html](Pilot.html)** and open the saved file in Chrome. On GitHub, choose **Download raw file** on the file page. If you have a checkout, open the file directly. Everything you need for the exercise is in that one file. No server, account, API key or desk access is needed.

You own the morning risk call for a fictional sterling rates desk. You see the reported one-day 99% VaR as a positive loss amount in GBP millions. Each release refers to a business close. The meeting takes place the next business morning. Times are UTC.

## Run the exercise

1. Start with the **warm-up**. Read the levels, 60-date history, five expected checks and dated notes. Enter your call, evidence, next action and responsible role. Use only invented information.
2. Choose **Lock & reveal v2**. Your first call stays on record. Compare it with the saved v2 result. The workflow receives the risk and control inputs. You also have the desk notes and release clock.
3. Record your final call. Say what you would keep, challenge or verify. Agreement and usefulness are separate judgements. If you cannot finish a stage, record the reason.
4. Continue through ten mornings. Only these ten decisions count in the summary. A separate follow-up comes after them.
5. Save your responses before reading the [discussion guide](DEBRIEF.md). **It contains spoilers.** Pick one decision where the result changed your reasoning, confirmed a judgement or made the job harder.

Use one tab. **Export JSON** before closing or moving the file and again at the end. Keep the backup private and outside your checkout. Browser storage varies for local files. If you see **Session only**, exporting is the only way to keep your work. To resume, reopen the same file in the same browser or choose **Restore JSON** in a fresh browser profile with a blank worksheet.

The interface withholds later information during the exercise. The file itself contains all the records. Avoid inspecting the source, tests and input files until you finish. The examples were deliberately selected. A solo review can expose missing evidence or unsafe behaviour. It cannot establish time savings, production error rates or independent analyst agreement.

## Rebuild and verify

From a clean repository root, use Python 3.12 with the [development dependencies](../../README.md#local-setup) installed. The commands below assume your virtual environment is active. Rebuilding needs no network access, Git metadata or external data.

```sh
python -B -m examples.daily_var_pilot.generate --check
python -m pytest -q tests/integration/test_daily_var_pilot.py
```

The first command checks both original SHA-256 digests and compares the complete worksheet **without writing it**. The tests also reload all twelve saved results and replay each one from freshly deserialised packs. Some scenarios deliberately exercise degraded evidence, so the default logger may print `operation` warnings.

To recreate the file, run the generator without `--check`. It writes only `Pilot.html` and stops before writing if either baseline digest changes.

```sh
python -B -m examples.daily_var_pilot.generate
```

[The generator](generate.py) builds a separate practice series and ten overlapping 60-date windows from 69 business dates in [the fictional schedule](scenarios.json). Each release uses its own frozen risk and control packs. The generator calls the public `start_daily_run_v2` with both indexes, then embeds the complete saved results alongside the human exhibits. The follow-up links to its original run. Desk notes never enter the workflow. The [HTML template](sheet.html), [styles](sheet.css) and [script](sheet.js) run entirely offline.

The `solo-1` results were first generated on revision `d6e2aed1f01b46307f253e32cbd25969c193f6e6`. The generator retains that provenance and checks the bytes produced by the current checkout. The case packet is built in memory. The browser uses a sorted encoding of that same packet to recognise compatible backups.

## Optional browser checks

With Google Chrome installed and the Node.js `playwright` package available, run the following from the repository root.

```sh
node examples/daily_var_pilot/worksheet-checks.cjs
```

These checks use isolated offline browser contexts and disposable fictional entries. They exercise the lock and reveal sequence, the correction, small screens, backup export, malformed imports, restore and unavailable browser storage. They do not read an existing browser profile or retain answers.
