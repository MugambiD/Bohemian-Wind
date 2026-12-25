# Standards, conditions and promises

> **[COMPLIANCE]** Three lists prepared by their user, without a verdict in any of them. Nothing here says that a requirement of a law, an authority or a financier is met. Which rules hold for a project is for its authorities and its financiers to say. It is no assessment against a standard, no legal advice, and not for financing decisions.

| | |
|---|---|
| Where | The last part of *Environmental and social screening*; in the tool *Restrictions register*; in the Word record of the restrictions |
| Label | Experimental |
| Code | `bohemian_wind/standards.py`, `bohemian_wind/environment/reviewer_questions.json` |
| Changes a project's result | No |

## A. Four published numbers beside the layout

From the World Bank Group's *Environmental, Health, and Safety Guidelines for Wind Energy* of 2015, each found in the text on 25 December 2026.

| Number | Where | What the page shows |
|---|---|---|
| 1.5 × tip height to places where people stay | Paragraph 60 | The mapped places that stand nearer to a tower, and to which |
| 30 hours of shadow flicker a year, worst case | Paragraph 39 | The places above it, from the project's own screening |
| 30 minutes on the worst day | Paragraph 39 | The same |
| 35 dB(A) within 2,000 m | Paragraph 20 | The program's level at the places within 2,000 m |

Each says **kept**, **not kept** or **not known** for the present layout, and names the places and the turbines. "Kept" needs a layout that is up to date and places that are mapped. Where none is mapped the answer is "not known", because an empty map does not say that nobody lives there.

**The 35 dB(A)** is a screening level and no limit. It tells whether a detailed noise study is due. The guideline means it as LA90, for a wind of 10 m/s at 10 m height. The program's level is an LAeq at the sound power you gave. So "kept" or "not kept" appears only when you have said that the sound power is stated for that wind, and what is taken off for LA90. In every other case the level stands beside the number, with the reason why it is not judged.

## B. What a reviewer asks

Fifty-two questions under the eight IFC Performance Standards of 2012. The topics were found in the standards at the paragraphs named with each question. The words are ours. They are examples and not the standard: read it at its source.

For each standard you say whether it applies: yes, no or not known, with the paper that says so. Each question is answered yes, no or not known, with its paper. **An answer without a paper stays "not known"**, and the page says that no paper has been named yet. You can add questions of your own, change the words of any, take some out, and bring the program's own back.

Beside each standard stands how many entries the [restrictions register](restrictions-register.md) holds in the domains it touches.

A question that is often asked, whether there is a year or more of bird and bat data, is not in the list: it was not found in Performance Standard 6 itself. Add it if your reviewer asks it.

## C. Conditions and promises

The entries of the register that are agreed or a condition of an authority, each with its paper, its date and its "valid until". One past its date is marked and stays in the list.

## What comes out

`four_numbers.csv`, `reviewer_questions.csv` and `conditions_and_promises.csv`, beside the files of the register. Each opens with the notice.

## How it was tested

`tests/test_standards_and_promises.py`, on an invented project:

- A home at 1.4 times the tip height from a turbine: not kept, with the home and the turbine named. At 1.6 times: kept.
- No homes, no layout, or a layout that is out of date: not known, never kept.
- A noise run for another wind or in LAeq: the level is shown and not judged.
- A question answered without a paper stays not known.
- Every file, the tool and the page's own figures are searched for words of a verdict, a score or a traffic light.

## Where it stops

- It works out the four numbers and nothing else. No question is answered by the program.
- It keeps the name of a paper and a link, no document, no task and no reminder.
- It reads no country's law, and no lender's own list.
