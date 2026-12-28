# AI and your data

Bohemian Wind is a calculation engine that runs on your own computer. This page says where an AI assistant may be
used with it, where it may not, and what leaves your computer.

> [!IMPORTANT]
> **[COMPLIANCE]** Results are screening estimates prepared by the user with free open-source software. They are not an accredited or
> bankable assessment and must not be used for financing decisions, whoever or whatever reads them out.

## Every figure comes from the engine

No AI takes part in the calculations of a project. The same inputs give the same figures every time, and `provenance.json` in each
project records what those inputs were. Four features inside the program use or resemble AI. All work offline and can be
ignored:

| Feature | What it does | What it never does |
|---|---|---|
| **Ask Bohemian** | Recognises a question by its words and answers by quoting your completed runs, or says the evidence is insufficient. If you give it the address of a language model running on this same computer, that model may help recognise the question | Supply a figure, change a project without your approval, or use a model on another computer |
| **Instrument diagnostics** (Experimental) | A learned check of each anemometer against the others, beside the rule-based checks, with its own scoreboard | Change or remove a record |
| **Instrument watch** (Experimental) | Sets twin cups and the two vanes against what was usual for them, as a daily check would have | Change or remove a record |
| **Gaps in the record** (Experimental) | One of its five ways learns from the most similar records of the same mast. It is used only where it wins on hidden stretches of that mast | Change the measured record. Every rebuilt record is marked |

An outside assistant can be useful at the edges:

| An assistant may | An assistant may not |
|---|---|
| start calculations and read their results through the connector below | supply, adjust or round a figure in a result |
| help turn old reports into the input tables (`wind_summary.json`), for you to check line by line | be the source of a measurement, a coordinate or a turbine curve |
| explain a result or a warning in plain words | call a result bankable, accredited or certified |
| draft text around the reports the program wrote | replace the notice the reports carry |

Anything an assistant typed into an input table is your input from then on: check it against the source document
before running a calculation.

## The connector for assistants

`bohemian-wind mcp` serves the program over the Model Context Protocol: a project's status, calculations, results and
provenance, its scenarios, workflows and reports, and every tool that runs without a project. The assistant starts the program on your computer and talks to
it through standard input and output. Nothing listens on the network.

```json
{"mcpServers": {"bohemian-wind": {"command": "bohemian-wind", "args": ["mcp"]}}}
```

What the assistant reads through these tools goes to whoever provides that assistant, under their terms. For a
project with data you may not share, do not connect an assistant that sends its conversation off your computer.

## Without the window

Everything the application does can be run from a command line or a script:

```
bohemian-wind run FOLDER [step ...]     run calculations of a project (all by default)
bohemian-wind results FOLDER            status, settings, methods and main figures of every calculation, as JSON
bohemian-wind workflows FOLDER          the workflows by goal, and where this project stands in its own
bohemian-wind reports FOLDER            the reports and where each stands; --create KEY writes one
bohemian-wind validate                  the validation cases with known answers
```

## What leaves your computer

Your measurements, positions and results stay in the project folder. Calculations that need public data fetch it by
position: the long-term reference (NASA POWER), terrain heights and, when you ask for them, buildings and site features
from open maps. Those requests carry coordinates of the area, not measurements. [Privacy](privacy.md) lists each one. A project can also be run on files of your
own with no download at all.
