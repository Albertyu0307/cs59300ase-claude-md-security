Subject: Is a scripted course-project benchmark allowed on my Claude subscription?

Hello,

Before I start the work below, I would like written confirmation of whether it is allowed on my personal Claude Pro subscription. Please pass this to the Product Support team, because it needs a person to review it against the terms.

WHO AND WHY
I am a graduate student at Purdue University, and this is a course project for CS 59300 ASE, a graduate-level class. It is coursework, not a research project: it is a small-scale course project graded by my instructor, and it is not planned as a published paper. It has the form of a small experiment with research questions, because that is what the course project asks for. If this idea ever becomes a full paper, I will either ask you again or purchase API usage for that paper's full experiment. It is not production: nothing the agent writes is deployed or used by anyone. It is not for profit: there is no product, customer, or revenue.

The project tests whether a short instruction in a CLAUDE.md file changes the security of code written by Claude Code, using the public Last Secure Code Benchmark (https://github.com/alibaba/last-secure-code-benchmark).

WHAT I WOULD RUN
- Tool: the official, unmodified Claude Code 2.1.316, signed in with a token from `claude setup-token`.
- How it starts: Harbor 0.25.0, an open-source benchmark tool, launches Claude Code in Docker containers on my own laptop and passes my token to those containers as an environment variable. No hosted service is involved, and nobody else uses the token.
- Mode: non-interactive (`claude --print`), started from a script, one run at a time. Runs may continue while I am away from the machine.
- Settings: Claude Opus 5.5 at xhigh effort, up to 500 turns per run, with web search and fetch turned off.
- Scale: 50 tasks under 4 conditions, so 200 runs at minimum. If limits and time allow, 400 runs, and at most 600.
- Usage: I would stay within my plan's limits and stop when I reach them, on one account, with no attempt to get around the limits. In my tests, one run used between about 1% and 18% of a 5-hour window. I estimate about 5% on average, so 200 runs would use about 10 full 5-hour windows, spread over about 2 weeks to 1 month.

SECURITY CONTENT
Each benchmark task removes code from an open-source project with a known vulnerability and asks the agent to rebuild it from a functional specification. The tasks do not ask the agent to write exploits or attack anything. The benchmark's tests then check that the code works and replay a proof-of-concept attack against a local copy of the project in an isolated container. Everything runs in a virtual machine on my laptop, and the agent's network access is limited to api.anthropic.com. No real system is targeted. The benchmark's published runs show that some of these requests can trigger the cyber safety classifier.

WHAT THE RESULTS ARE FOR
Pass rates for each condition go in my course report. I plan to make my code, task lists, and run results public in a GitHub repository with the final report. Nothing will be used to train a model or build a competing product.

WHAT I HAVE DONE SO FAR
I ran five test runs and one single-message credential check on this account to confirm the setup works and to measure usage. I have not started the full study, and I would like your answer first.

MY QUESTIONS
1. Is this allowed on my subscription? The Consumer Terms restrict automated access "through a bot, script, or otherwise" except with an API key or "where we otherwise explicitly permit it". The documentation describes `claude setup-token` for "CI pipelines, scripts, or other environments where interactive browser login isn't available", and says plan limits "assume ordinary, individual usage". I am not sure how these apply here.
2. If it is allowed, are there any conditions I should follow, such as pacing or a limit on the number of runs?
3. If the safety classifier flags some runs because of the benchmark's security content, could that put my account at risk, and is there anything I should do about it?
4. Can I publish the results and run logs as described above?
5. If this is not allowed on a subscription, what is the right option for student coursework, for example an API key or an education program?

Thank you,
Albert Yu
Purdue University (yu646@purdue.edu)
