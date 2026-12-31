# The cost table

**What it does.** Takes your own costs item by item, prices them on the turbines, the capacity, the lengths and the bill of quantities, and shows what each item comes to, what it rests on, and which items nobody has priced.

> **[COMPLIANCE]** The costs are yours, and unchecked. A developer's comparison of options from your own figures: not a financial model for a lender, and not for financing decisions.

| | |
|---|---|
| Tool | Cost table (`bohemian-wind tool run cost_table`), module *Project economics* |
| Label | Experimental |
| Code | `bohemian_wind/economics/costs.py` |
| Changes a project's result | No |

The program holds no price list. Run the tool without a table and it writes an empty one: 22 items, no amounts.

## The table

A CSV or JSON file with one row for each cost. An item can have several rows.

| Column | What it takes |
|---|---|
| `item` | One of the 22, or a name of your own with its `group` |
| `group` | `capital`, `yearly`, `replacement` or `end`. Known for the 22 items |
| `amount` | Your cost, zero or more. Empty: not considered |
| `per` | What the amount is counted by (below) |
| `years` | Capital: 0 is the last year of construction, -1 the one before. Replacement: `12; 20`. Yearly: `1 to 5`, `6 on` |
| `basis` | `quote`, `estimate`, `assumed`, `in another item` or `not considered` |
| `source`, `date`, `description` | In your words |
| `low`, `high` | Amounts, or changes such as `-10%` and `+25%` |
| `shape` | `triangular` (when left empty), `uniform` or `normal` |
| `alternative` | The [alternatives](alternatives.md) the row belongs to, with semicolons between them. Empty: all of them |
| `currency`, `price_year` | One of each for the whole table |

The 22 items:

- **Capital:** turbine supply, transport and erection, foundations, roads, crane pads, collector network, substation, export line, grid connection, land purchase, development before construction, owner's costs, contingency.
- **Yearly:** operation and maintenance (fixed, and per MWh), land rent, insurance, grid charges, community payments.
- **Later:** replacements, decommissioning, residual value.

## Counting

| `per` | The amount is multiplied by |
|---|---|
| `in all` | 1 |
| `turbine`, `MW`, `m2 rotor` | The number of turbines, the capacity, turbines × π D² / 4 |
| `km of road`, `m3 of concrete`, `ha of land` | The quantity of that name, turned into that unit |
| `bill` | The amounts of a priced bill of quantities, summed for that part (below) |
| `% of capital` | For a capital item: the capital items given as amounts, so no percentage is taken of another. For the other groups: the whole capital |
| `% of turbines` | Any other capital item, by its name |
| `MWh`, `% of revenue` | The year's energy or revenue. Yearly items only |

A replacement counts in full in each of its years. A capital item with several years is spread evenly over them.

**Quantities** come from a CSV with `item`, `quantity` and `unit`, from the `lengths.csv` of *Road, cable and grid line lengths*, from what you type, or from a project's layout. Give the totals of the whole wind farm. In a project the lengths and quantities of [From the layout to its cost](design-chain.md) are taken. A layout alone gives the shortest straight tree between its turbines, called rough lengths, and the tool warns that real routes are longer. The same quantity in two files is refused.

**A priced bill.** A CSV with `part`, `item`, `unit`, `quantity`, `rate`, `amount` and `currency` gives its quantities, and the sum of the amounts of each part. An item counted by `bill` takes the sum of its part: `Roads` for roads, `Crane pads` for crane pads, `Foundations` for foundations, and `bill of crossings` for any other. The amount in your table multiplies it: 1 for the bill as it stands, with 0.8 and 1.5 as a range. The bill's own contingency is not taken, because the table has one. Lines without a rate are named.

## What it refuses

- A price on a quantity nobody gave. It is not taken as zero, and it is not left out.
- Two currencies, in the table or between the table and the bill, or prices of two years. The program converts neither.
- A number that can be read in two ways, such as `1.400` in a file that writes commas for decimals.
- A low above the amount, a high below it, or one without the other.

## Limits

- No price is checked. A wrong cost gives a wrong answer with the same confidence.
- The list of 22 items is a reminder, not proof that nothing is forgotten. Taxes and import duties, interest during construction, permits and warranties are not among them: add them as items of your own.
- What an item left out would cost is unknown. The total says how many there are, never how much.

## How it was tested

`tests/test_cost_table.py`, 47 tests:

| Case | Known answer | Got |
|---|---|---|
| Fifteen items, every way of counting | Sums by hand | the same |
| Five invented quantities in mixed units, two rows of one name | 3.0 km, range 2.9 to 3.4 km | the same |
| A contract for years 1 to 5 and another from 6 on | 10, 11, 10, 14, 14 in years 1, 3, 5, 6, 25 | the same |
| The invented example | 59.324 million × 1.10 = 65,256,400 | the same |
| Written as CSV and as JSON, and read again | every item as before | the same |
| A file with `;`, decimal commas and an old Windows code page | read | read |
| 14 wrong rows, 7 unclear numbers, mixed currencies and years | refused, with the line | refused |
