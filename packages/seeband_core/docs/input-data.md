# Input data

`data_parser.parse_table` reads measured data from text, as separate files or as one table, following the Conventions page of the design.

## Format

- Columns are separated by spaces, tabs or a comma with any spaces around it, or by semicolons if the first row of numbers has one. A comma at the end of a line, or a semicolon in a file of them, is ignored. Double quotes around a field are left out; an empty field in quotes is a `missing_value`, and `#` starts a comment in quotes too.
- Numbers use a decimal point or a decimal comma, as described under [Decimal commas](#decimal-commas).
- Blank lines and anything after `#` are skipped. Line numbers count every line, as an editor does.
- Each column is read in a unit, and measurements come out in SI: K, V/K, Ω·m and m³/C. The unit is the one a user chose for the column, or else the one its header names, or else SI.
- A column of σ takes the place of ρ. It comes out as the measurement `resistivity`, ρ = 1/σ, as described under [Conductivity](#conductivity).

### Decimal commas

`column_layout.find_layout` decides once for the whole text, and reads a comma as decimal only where it can be nothing else.

| Text                                                                | Reads as                                                            |
| ------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `300,5;1,2`, `300,5 1,2`, or a tab between them                     | 300.5 and 1.2                                                       |
| `"300,5","1,2"`                                                     | 300.5 and 1.2                                                       |
| `300.5;1.2`, `300.5,1.2`                                            | 300.5 and 1.2                                                       |
| `300,5,1,2`                                                         | error `decimal_comma`, as it may be two numbers or four             |
| `300,0,00012`, whatever the header names                            | error `decimal_comma`, as no whole number is written `00012`        |
| `1,200.5` with a tab, or commas in one column and points in another | error `mixed_decimals`                                              |
| `300,120,15` in every row                                           | three columns if the header names three, else error `decimal_comma` |
| `300,5` alone                                                       | T = 300 and a value of 5                                            |

`decimal_comma` needs a text with no decimal point where, in every row of more than two fields, two neighbouring fields could be one number. So `300, 120, 15` with spaces, `300,-120,-15` and `300,1e-6,2e-5` stay three columns. A header with units between its commas, as `T, K, S, uV/K`, does not count as naming each column. `300,45 1` under `T,S,rho` is the same error, as the header fits only if the comma separates.

Between quotes, `"1,250"` in a file where every quoted comma could mark thousands is the error `thousands_comma`, as a program with a decimal point writes 1250 so. One number such as `"0,045"` or `"45,3"` settles that the commas are decimal.

With no quotes, a comma for thousands reads as decimal: `1,200` with a tab or a semicolon and no decimal point in the text reads as 1.2. `texts` keeps each value as written, and `to_si` converts it from that text.

## Units

| Quantity | Units (`Unit`)                                    | Factor to SI              |
| -------- | ------------------------------------------------- | ------------------------- |
| T        | `K`, `C` (°C)                                     | 1; °C adds 273.15         |
| S        | `V/K`, `uV/K`, `mV/K`                             | 1, 1e-6, 1e-3             |
| ρ        | `Ohm*m`, `Ohm*cm`, `mOhm*cm`, `uOhm*m`, `uOhm*cm` | 1, 1e-2, 1e-5, 1e-6, 1e-8 |
| σ        | `S/m`, `S/cm`                                     | 1, 100                    |
| R_H      | `m^3/C`, `cm^3/C`                                 | 1, 1e-6                   |

`UNITS` holds this table as a power of ten and an offset for each unit, and `to_si` applies it in decimal, to the value as written, with one rounding. So `50.1` in µV/K gives the very float that `5.01e-5` in V/K does, and `26.85` °C that of `300` K. A float product would not: `50 * 1e-6` is `4.9999999999999996e-05`, and a fit turns that last bit into differences of about 1e-8 in its parameters. A fit from the same data in µV/K and mΩ·cm, or in mV/K with Ω·cm or µΩ·cm, equals the fit from SI to 1e-12 relative (`test_a_fit_from_lab_units_equals_the_fit_from_si`). Ω·cm suits semiconductors, µΩ·cm metals (FS23). `ParsedTable.units` gives the unit each mapped column was read in, and `columns` keeps the values as written, for a preview.

A header's unit is read in any usual spelling: spaces, `*`, `·`, `⋅` and `^` do not matter, `µ`, `μ` and `u` are the same, `Ω` is `Ohm` (the Greek capital and the ohm sign U+2126, which Excel and Windows write), and `³` is `3`. So `S (µV/K)`, `rho (mΩ·cm)` and `RH (cm³/C)` read in those units. σ also reads `1/Ohm m`, `1/Ω cm`, `Ohm^-1 m^-1` and `Ohm^-1 cm^-1` as S/m and S/cm, but not `1/(Ohm m)`, as brackets inside a unit end it. Case does matter for a leading `M`, as mega is not milli: `MOhm cm` is not read as `mOhm cm`.

A unit chosen for a column that its quantity cannot have, such as `cm^3/C` for S, is the error `unit_not_allowed`, and nothing is read.

### A unit that looks wrong

The largest |value| of each quantity, in SI, outside these limits gives the warning `implausible_magnitude` on its column. The values are still read as written.

| Quantity | Limits            |
| -------- | ----------------- |
| S        | 1e-7 to 1e-2 V/K  |
| ρ        | 1e-10 to 1 Ω·m    |
| σ        | 1 to 1e10 S/m     |
| R_H      | 1e-13 to 0.1 m³/C |

This catches µV/K read as V/K, which is 1e6 too large. The warning says which limit was passed, as `direction`, `above` or `below`, and carries no value. mV/K and Ω·cm are read, as labs often write them: before they were, the advice to choose µV/K or mΩ·cm for such a file gave values 1000 times too small with no warning. It does not catch every wrong unit: the `02_SiP` example reaches ρ = 0.16 Ω·m and |R_H| = 0.013 m³/C, so a resistivity in mΩ·cm or a Hall coefficient in cm³/C read as SI can look possible. For those, only the unit chosen for the column protects the result.

Only the largest |value| is checked, and T is not checked at all. These mistakes give no warning:

| Mistake                                          | Passes without a warning when                                |
| ------------------------------------------------ | ------------------------------------------------------------ |
| T in °C read as K, or T in K read as °C          | always                                                       |
| ρ in Ω·cm read as Ω·m (100× too large)           | ρ up to 1 Ω·cm                                               |
| ρ in mΩ·cm read as Ω·m (1e5 too large)           | ρ up to 1 mΩ·cm, as in many good thermoelectrics             |
| ρ in µΩ·m read as Ω·m (1e6 too large)            | ρ up to 1 µΩ·m                                               |
| ρ in µΩ·cm read as Ω·m (1e8 too large)           | ρ up to 1 µΩ·cm; metals, from about 2 µΩ·cm, get the warning |
| ρ in mΩ·cm read as µΩ·m, or the other way (10×)  | always                                                       |
| ρ in µΩ·cm read as µΩ·m, or the other way (100×) | always                                                       |
| ρ in mΩ·cm read as µΩ·cm (1000× too small)       | ρ from 0.01 mΩ·cm, so almost always                          |
| ρ in µΩ·cm read as mΩ·cm (1000× too large)       | always                                                       |
| ρ in Ω·m read as mΩ·cm or µΩ·m                   | ρ from 1e-5 or 1e-4 Ω·m                                      |
| ρ in Ω·m read as µΩ·cm (1e8 too small)           | ρ from 0.01 Ω·m                                              |
| R_H in cm³/C read as m³/C (1e6 too large)        | \|R_H\| up to 0.1 cm³/C, carriers from about 6e19 cm⁻³       |
| R_H in m³/C read as cm³/C                        | \|R_H\| from 1e-7 m³/C                                       |
| S in mV/K read as V/K (1000× too large)          | \|S\| up to 0.01 mV/K, that is 10 µV/K                       |
| S in µV/K read as mV/K (1000× too large)         | \|S\| up to 10 µV/K                                          |
| S in mV/K read as µV/K (1000× too small)         | \|S\| from 0.1 mV/K, that is 100 µV/K                        |
| separate files with T in different units         | always here, as the parser reads one file at a time          |

`test_the_documented_silent_mistakes_pass_and_end_where_the_table_says` checks each row with a unit against `PLAUSIBLE_MAGNITUDE`, so the table and the limits cannot drift apart. A unit select cannot tell these apart either: the first row as written beside its SI value is what shows a wrong choice.

`unit_assumed` says when a header names a unit that was not used. A column with no unit in its header is read in SI with no warning. The web app compares the T ranges of separate files, and marks a unit nothing named (FS22).

`unit_sources` says where each column's unit came from, so that a client can show a unit nothing named:

| Source    | Meaning                                                                                      |
| --------- | -------------------------------------------------------------------------------------------- |
| `chosen`  | the user chose it, also when it is SI                                                        |
| `header`  | the column's header named it                                                                 |
| `default` | SI, as nothing named a unit, or the header named one the parser cannot read (`unit_assumed`) |

A file with no header has every column `default` until a user chooses.

## Headers

Any lines before the first row of numbers are text, and the last of them is the header. A line is text if a field does not start like a number, so a typo such as `3O0 1e-6` is an error on its line and does not become a header.

| Quantity | Recognised headers     | Unit in brackets, if given    |
| -------- | ---------------------- | ----------------------------- |
| T        | T, T_K, temp           | K, °C (also C, degC, ℃)       |
| S        | S, seebeck             | V/K, µV/K, mV/K               |
| ρ        | rho, ρ, resistivity    | Ω·m, Ω·cm, mΩ·cm, µΩ·m, µΩ·cm |
| σ        | sigma, σ, conductivity | S/m, S/cm                     |
| R_H      | RH, R_H, hall          | m^3/C, m³/C                   |

Names are matched without regard to case, except `T` and `S`: lower-case `t` and `s` usually mean time and a standard deviation.

Where it is not clear what a column holds, the parser leaves it unassigned, because a wrong guess gives numbers that look fine. A user assigns it with `with_mapping`, or by passing `mapping` to `parse_table`.

- A column with a unit in brackets that the parser cannot read, such as `S (nV/K)`, is not assigned, because its values would be wrong by a factor. Assigning it by hand reads it in SI with the warning `unit_assumed`, or in a unit chosen for it with no warning.
- A column assigned by hand keeps a unit its header names, such as `Svalues (uV/K)`.
- A file with no header takes its first column as T. With two columns, the second is the quantity passed as `expected`. With more, the rest are not assigned. `headers` is then left out, and the web app asks the user what the columns hold before using it (D28).
- A header with a different number of columns from the data gives no assignments.

## Problems

Problems are codes, with a line and column where they apply, and no text or measured values. A client translates them. Any error leaves `measurements` empty, and `columns` keeps the rows that could be read, for a preview.

| Code                           | Kind    | Meaning                                                                                                                                                                               |
| ------------------------------ | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `no_data`                      | error   | no row of numbers                                                                                                                                                                     |
| `wrong_encoding`               | error   | no row of numbers, in a text with NUL or replacement characters, such as UTF-16 read as UTF-8                                                                                         |
| `line_too_long`                | error   | a line over 2000 characters                                                                                                                                                           |
| `too_many_problems`            | error   | the list stopped at the line that reached 50 errors                                                                                                                                   |
| `too_few_columns`              | error   | a line with one number                                                                                                                                                                |
| `wrong_column_count`           | error   | a line with a different number of columns from the first row                                                                                                                          |
| `missing_value`                | error   | an empty field, as in `400,,2`                                                                                                                                                        |
| `not_numeric`, `not_finite`    | error   | a value that is not a finite number. `nan` and `inf` are not numeric, and `1e999` is not finite. A value such as `1e-99999999999999999999` reads as 0, as float reads it, in any unit |
| `decimal_comma`                | error   | commas that may be decimal or separate columns. Once for the whole text, with a line only where a row mixes spaces and commas                                                         |
| `mixed_decimals`               | error   | numbers with both decimal commas and decimal points, once, on the line where the second of them appears                                                                               |
| `thousands_comma`              | error   | quoted numbers whose commas may all mark thousands, once for the whole text                                                                                                           |
| `too_few_rows`                 | error   | fewer than 2 rows                                                                                                                                                                     |
| `missing_temperature`          | error   | no column is T. A user can still assign one                                                                                                                                           |
| `non_positive_temperature`     | error   | T of 0 K or below, after conversion, so -50 °C is fine and -300 °C is not                                                                                                             |
| `negative_resistivity`         | error   | a resistivity below 0, which no measurement gives (D28)                                                                                                                               |
| `non_positive_conductivity`    | error   | a conductivity of 0 or below, after conversion, which has no resistivity. One under about 6e-309 S/m, whose 1/σ overflows, counts too                                                 |
| `resistivity_and_conductivity` | error   | a mapping with both ρ and σ, on the σ column, as a fit takes one resistivity                                                                                                          |
| `repeated_role`                | error   | a mapping that uses a quantity twice                                                                                                                                                  |
| `unit_not_allowed`             | error   | a unit chosen for a column that its quantity cannot have                                                                                                                              |
| `preamble_skipped`             | warning | a line of text before the header, which is left out                                                                                                                                   |
| `header_mismatch`              | warning | a header with a different number of columns from the data                                                                                                                             |
| `unit_differs`                 | warning | a column with a unit the parser cannot read, which is not assigned                                                                                                                    |
| `unit_assumed`                 | warning | a column with such a unit that a user assigned with no unit chosen, read in SI                                                                                                        |
| `implausible_magnitude`        | warning | the largest value of a quantity is outside the limits above, which suggests a wrong unit. `direction` says whether it is `above` the upper limit or `below` the lower one             |
| `repeated_header`              | warning | a second column for one quantity, which is not assigned. ρ and σ count as one, so the first of them is kept                                                                           |
| `columns_need_assigning`       | warning | more than two columns with no header                                                                                                                                                  |
| `expected_not_found`           | warning | the `expected` quantity is not among the assigned columns                                                                                                                             |
| `no_quantity`                  | warning | no column holds a quantity, so there are no measurements                                                                                                                              |
| `few_rows`                     | warning | fewer than 6 distinct temperatures, which leaves the degree 5 fit for DPB start values undetermined                                                                                   |
| `unsorted_temperature`         | warning | rows were not in order of T, so `measurements` is sorted. `columns` keeps the order of the text                                                                                       |
| `duplicate_temperature`        | warning | a repeated T, which stays in place                                                                                                                                                    |

`01_Fe2VAl09Si01_hall.txt` from the desktop examples measures 100 K twice, so this warning appears on real data.

## Conductivity

A file can hold σ(T) in place of ρ(T), as many measurements give σ (D31).

- `expected="conductivity"` reads the second column of a file with two columns and no header as σ. A file of ρ meets an `expected` conductivity, and a file of σ an `expected` resistivity, with no `expected_not_found`, as both give the same quantity.
- The column is read in its unit and converted to S/m in decimal, as any other. `implausible_magnitude` checks σ as loaded.
- `measured_points.resistivity_from_conductivity` then gives ρ = 1/σ, the float nearest the quotient, and this is the only place σ becomes ρ. `measurements["resistivity"]` holds it, and `loaded_as["resistivity"]` is `conductivity`. Every other measurement has `loaded_as` equal to its quantity.
- Interpolation, fits, curves and the RMSE all work on that ρ. So a file of σ gives exactly what a file of 1/σ loaded as ρ gives, and the RMSE of ρ compares a curve with 1/σ. Interpolating σ, or an RMSE of σ, would give other numbers from the same data, and was not chosen.
- `columns` and `texts` keep σ as written, for a preview.

## Differences from the desktop

D22 records these. In the desktop's parser:

- A line it reads badly can be dropped without a word, such as `-300 1`, or can read wrongly, such as `400` becoming T = S = 400. `400 nan` passes through as NaN.
- Two spaces, double tabs, a comma and a space, a trailing comma, or three columns make the whole file fail.

Here, any line it cannot read is an error with its line number, and those separators work. Three or more columns read, but stay unassigned. Sorting changes which neural net an unsorted file gets, as P9 intends.

## Example files

`tests/fixtures/examples` holds the 9 example files from SeeBand, byte for byte, matching the hashes in the golden results. `NOTICE` records where they come from. SeeBand's license covers its software and documentation, and it does not say whether that includes these measurements or where they come from, so the authors should confirm this (P1).
