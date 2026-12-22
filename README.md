# Touchstone S-Parameter Viewer

Developed by Ray Anderson WB6TPU with assistance from Claude.ai.
Copyright (C) 2026 Raymond E. Anderson. Released under the GNU General Public
License, version 3 or later — see **License** at the end of this document.

A desktop application for inspecting Touchstone network-parameter files. It
plots data on a Smith chart or on Cartesian axes against frequency, lists the
numbers in a table, compares two files against each other, re-terminates the
network at arbitrary impedances, and places frequency and level markers with a
numerical readout.

---

## Requirements

- Python 3.7 or later
- `numpy`
- `matplotlib`
- `tkinter` (part of the standard library on Windows and macOS; on Debian or
  Ubuntu install `python3-tk`)

```
pip install numpy matplotlib
```

## Installation

Save the program as `touchstone_viewer.py`. There is nothing else to install.

## Running

```
python touchstone_viewer.py
```

The window opens with the controls down the left side and the display area on
the right. Click **Load A** to open a file.

---

## Supported File Formats

### Version 1.x (`.sNp`)

The port count comes from the extension, so `.s2p` is a 2-port file and `.s4p`
is a 4-port file. The option line is parsed in any order and every field is
optional:

```
# <frequency unit> <parameter type> <format> R <reference impedance>
```

- Frequency units: `Hz`, `kHz`, `MHz`, `GHz` (default `GHz`)
- Parameter types: `S`, `Y`, `Z`, `H`, `G` (default `S`)
- Formats: `MA` (magnitude/angle), `DB` (dB/angle), `RI` (real/imaginary)
  (default `MA`)
- Reference impedance: default 50 Ω

For 2-port files the column order is the Touchstone standard
**S11, S21, S12, S22**. Data for one frequency point may be split across
several physical lines. A trailing noise-parameter block — recognised because
its first frequency does not continue the sweep — is skipped.

### Version 2.x

A file is treated as Version 2 when it begins with `[Version] 2.0`. Any
extension works, including `.ts`. These keywords are honoured:

| Keyword | Effect |
|---|---|
| `[Version]` | Selects Version 2 parsing |
| `[Number of Ports]` | Required; sets the port count |
| `[Two-Port Data Order]` | `12_21` or `21_12`; missing is treated as `12_21` with a warning |
| `[Number of Frequencies]` | Cross-checked against the data actually read |
| `[Reference]` | Per-port reference impedances; values may continue on following lines |
| `[Matrix Format]` | `Full`, `Lower` or `Upper`; triangular data is mirrored |
| `[Mixed-Mode Order]` | Renames parameters, e.g. `SDD21`, `SCC21`, `SSD21` |
| `[Network Data]` | Begins the network data block |
| `[Noise Data]` | Noise data is skipped |
| `[Begin Information]` … `[End Information]` | Skipped |
| `[End]` | Stops parsing |

Comments begin with `!` and may appear anywhere, including at the end of a
data line.

---

## Interface Overview

The left-hand column holds, from the top:

- **Files** — load file A, load file B, clear B.
- **View** — Smith Chart, Cartesian, Data Table.
- **Parameters** — one checkbox per matrix entry, laid out as the N × N matrix,
  each with a trace-colour swatch.
- **Port Terminations** — re-terminate the network.
- **View options** — only the active view's panel is shown.
- **File Info** — version, port count, point count, sweep range, parameter
  type, data format and the file's reference impedances.

The marker entry rows sit above the plot; the cursor readout line and the
marker readout table sit below it.

---

## Comparing Two Files

**Load A**, then **Load B**. Both files are plotted together:

- File A is drawn with a solid line, file B with a dashed line.
- A parameter keeps its colour across both files, so A and B of the same
  parameter are directly comparable.
- Trace labels become `S21 [A]` and `S21 [B]`.
- The legend names both files with their line styles.
- **Clear** removes file B.

Warnings appear on load if the two files disagree in parameter type, port count
or mixed-mode status. Only parameters present in both files are compared.

Plots never interpolate: each file is drawn on its own frequency points. The
**Data Table** does interpolate, because its rows need a common grid — file B
is resampled onto file A's frequencies, and the status line says so. Table
cells outside file B's sweep are left blank.

Port terminations are shared by both files.

---

## Colours and Saved Settings

Every colour choice is kept in `~/.touchstone_viewer.json` and restored the
next time the program starts. If the file cannot be written, a warning appears
once and the colours still apply for the session.

- **Smith chart grid** — the impedance and admittance families have separate,
  individually selectable colours (*Smith Chart Options → Grid line colours*).
  Each family keeps its own colour whether it is shown alone or alongside the
  other, which makes the **Both** view readable. **Reset** restores grey and
  red.
- **Cartesian grid** — its own colour (*Cartesian Options → Grid colour*),
  with a **Reset**.
- **Traces** — click a parameter's swatch in the **Parameters** panel to set
  that parameter's colour. The choice applies to both the Smith chart and the
  Cartesian plot. **Reset colours** returns the loaded file's parameters to the
  default cycle.

The colour controls exist mainly as an accessibility feature: users who cannot
easily separate grey from red, or who need higher contrast, can choose
combinations that work for them, and those choices persist.

The settings file holds only colours. Nothing else about a session is saved.

---

## Markers

Up to six markers, **M1** … **M6**, each with its own colour. Type into a
marker box and press Enter.

### Frequency markers

A bare number is a frequency in the plot's current unit. An explicit prefix
overrides that, so these all work:

```
1.5        145M        2.4 GHz        900k
```

### Level markers

A level marker is placed where a trace crosses a value:

```
S21=-3            first crossing of -3 dB
S11 = -20:2       second crossing of -20 dB
S21[B]=-3         file B's trace
S21 deg = 90      a phase crossing, in degrees
```

The quantity defaults to dB. The number after `:` or `#` selects which
crossing, counting from 1.

### The level-marker helper

The row below the marker boxes places markers on *every* crossing at once:
choose a trace, choose **dB** or **deg**, type a level and press **Add**. Free
marker slots are filled in order and the status line reports what was placed —
for example *"Added M1, M2: S21 crosses −3 dB twice."* **Clear** empties all
six slots.

### The readout table

Below the plot, one row per marker:

- the marker name and the specification that placed it,
- the frequency,
- the value of every plotted trace at that frequency.

**The defining-parameter column.** When a level marker is placed on a
parameter that is not currently plotted, the table adds a column for that
parameter in the quantity the marker was defined in, so the number that set
the marker is always visible:

```
Marker  Set by         Freq (GHz)   S11        S21 (dB)
M1      S21 = -40 dB   0.657935     -0.000 dB  -40.000 dB
```

The column disappears as soon as that parameter is ticked on, since its value
is then already in the table. Markers sharing a defining trace and quantity
share one column. The helper's status line also notes when the parameter you
picked is not on screen.

If a marker's level is never reached, its row shows *"not reached in the
sweep"*; if you asked for crossing 4 and there are only two, it says so.

### What markers show

- **Smith chart** — a ring on each trace at the marker frequency. Reflection
  parameters read out as an impedance, transmission parameters as magnitude and
  angle.
- **Cartesian** — a vertical dotted line, a label above the axes, and a dot on
  each trace. A marker outside the current x-limits is still listed in the
  table, flagged with `*`, but no line is drawn. Labels stagger vertically so
  nearby markers stay legible.

---

## Views

### Smith Chart

Requires S-parameters; Y, Z, H and G files are directed to the other views.

**Grid** — selectable between **Impedance**, **Admittance** and **Both**. The
admittance grid is the impedance grid mirrored about the imaginary axis:
constant-conductance circles and constant-susceptance arcs. A small black dot
marks the chart centre (Γ = 0) as a fixed landmark when the view is zoomed in.

**Traces** — each trace is drawn with small point markers, an open circle at
the sweep start and a filled square at the end. The legend's **Start** and
**End** entries carry the actual frequencies, so the sweep direction is
unambiguous:

```
Start 0.01 GHz
End 3 GHz
```

If the two loaded files begin or end at different frequencies, the entry names
each one — `Start  A 0.01, B 0.05 GHz`.

**Overlays** — both accept a list of values separated by commas or spaces, up
to eight each; an invalid entry turns the box's text red.

- **Constant-Q arcs** — the locus of impedances with |X|/R = Q, drawn as a
  mirrored pair of arcs and labelled at the apex. Q is scale-invariant, so the
  arcs do not depend on the reference impedance.
- **VSWR circles** — circles of constant |Γ| = (S−1)/(S+1), labelled at the
  top.

**Cursor readout** — the line below the plot always shows the impedance under
the cursor:

```
Z = 48.21 + j12.44 Ω    Γ = 0.137∠71.2°   VSWR = 1.318   Q = 0.258
```

In the Admittance or Both view the admittance in mS is included. Within about
12 pixels of a plotted data point the readout also identifies the trace and its
frequency; for a reflection parameter it then uses that port's own termination
as the normalising impedance.

The chart title names the impedance the readout is normalised to. That is the
termination of the first selected reflection parameter's port, or port 1 if no
reflection parameter is selected.

### Cartesian Plots

**Quantities** — Magnitude, Phase or Group Delay, one at a time.

- **Magnitude** in dB or linear.
- **Phase** in degrees, wrapped or unwrapped. Wrapped phase is broken with gaps
  at ±180° so no vertical lines are drawn across the plot.
- **Group delay** with an adjustable aperture (see *Calculation Details*). The
  unit scales automatically to s, ms, µs, ns or ps.

Group delay is available for every parameter, reflection parameters included.

**Frequency axis** — linear or logarithmic. On a log axis the tick labels are
plain numbers rather than scientific notation, with minor labels at the 2 and 5
positions when the sweep covers three decades or fewer.

**Vertical scale** — the y-axis is always ten divisions. **Scale/div** and
**Center** can be typed in, and **Auto** returns to a fitted 1-2-5 scale.
Each quantity keeps its own setting, so switching between magnitude, phase and
group delay does not disturb the others. Loading a different file resets them.

**Cursor readout** — the line below the plot shows the cursor position and,
for each trace, that trace's value at its own data point nearest the cursor, at
the same precision as the data table:

```
Cursor: 1.1032 GHz, -46.8 dB     |     1.1 GHz:   S11 = -46.993 dB    S21 = -0.021 dB
```

This reads real data points, not an interpolation, which is why it can be
compared directly against the table.

### Data Table

Every frequency point in rows, the selected parameters in columns.

**Formats** — dB/angle, magnitude/angle or real/imaginary.

**Group delay** — the optional **Include group delay** adds a GD column per
parameter, with the same aperture and null-jump settings as the plot.

**Difference columns** — with two files loaded, **Add A − B difference
columns** appends, per parameter, the difference in the chosen format, the
magnitude of the complex difference |ΔS|, and the group-delay difference when
GD is included. Phase differences are folded into ±180°.

**Export CSV** writes exactly what is displayed, with the source filenames as
comment rows at the top and full precision in the data.

The status line reports the point and parameter counts, which files are loaded,
whether B was interpolated, the GD aperture and any non-default terminations.

---

## Port Terminations

The network can be re-terminated to see its response with impedances other than
the file's reference. Available for single-ended S-parameter data; mixed-mode
and non-S-parameter files are fixed at the file reference.

- **Port** — `All`, or an individual port number.
- **R (Ω)** — the termination resistance.
- **∥ C (pF)** — a capacitance in parallel with that resistance, so the
  termination need not be purely real.
- **File** — restore file A's reference impedances and zero capacitance.

Press Enter or move focus away to apply a typed value. The label below shows
the terminations in force and notes when they are still the file's own.

The chart title (Cartesian) and the table status line both report non-default
terminations, so a plot is never silently re-terminated.

### How it is computed

Changing **R** renormalises the S-matrix on a power-wave basis:

```
S' = K (S − G)(I − G S)⁻¹ K⁻¹
G_k = (Z'_k − Z_k)/(Z'_k + Z_k)
K_k = (Z_k + Z'_k)/(2 √(Z_k Z'_k))
```

Adding **C** then embeds a shunt capacitor at each port as a two-port adapter.
With y = jωC_k·R_k:

```
A11 = A22 = −y/(2 + y)
A12 = A21 = 2/(2 + y)
S'  = A11 + A12 S (I − A22 S)⁻¹ A21
```

Renormalisation happens first, then the capacitors, so the capacitance is
always in parallel with the resistance actually in use. Results are cached per
termination set, so repeated wheel steps are fast.

---

## Mouse and Toolbar Controls

| Action | Effect |
|---|---|
| Wheel over Smith chart | Adjust the termination (R or C, per **Wheel adjusts**) |
| Wheel over Cartesian plot | Scale/div, in a 1-2-5 sequence; up zooms in |
| Shift + wheel over Cartesian | Shift the view by one division |
| Ctrl + wheel | Adjust the termination from either plot |
| Ctrl + Shift + wheel | Fine termination steps (≈1% instead of ≈5%) |
| Toolbar zoom / pan | Standard Matplotlib box zoom and pan |
| Toolbar **Home** | Return to default conditions |
| Toolbar save | Export the figure as PNG, PDF, SVG and so on |

**Home** is a full reset of the view, not just of the zoom: it discards the
zoom and pan history and returns the Cartesian vertical scale to **Auto**.
After a long session of scale and offset adjustments one click restores the
fitted default.

Termination steps snap to round numbers. From zero, the first capacitance step
is a round value whose reactance is about ten times the port resistance at the
top of the sweep; stepping below that returns to exactly zero.

---

## Calculation Details

**Group delay** is τ = −dφ/dω, computed from the unwrapped phase as a
difference between the points *i−h* and *i+h*, clipped at the band edges. The
aperture *h* is the **GD aperture (± pts)** setting, 1 to 50. A wider aperture
suppresses noise at the cost of frequency resolution.

**Remove null phase jumps** (on by default) addresses an artefact rather than a
calculation error. Where a trace passes through or very near a null — the
reflection zeros of a lossless filter, for example — its phase steps by 180°
between adjacent points. That step is not phase slope, but it enters the
difference as one, producing a large spurious delay spike. With the option
enabled, any step larger than 90° occurring where the magnitude is below 10% of
the trace maximum has 180° removed. Turn it off to see the raw derivative.

Reflection and transmission parameters of a lossless symmetric two-port often
show *identical* group delay. This is expected, not a bug: their phases differ
by a constant 90°, and a constant offset has no slope.

**Marker interpolation** differs between the two views, deliberately.

- On the **Smith chart** the drawn segment between two samples *is* the
  straight line between the two complex values, so markers interpolate the
  complex value. The ring then sits on the curve.
- On **Cartesian** plots markers interpolate the *plotted quantity* as drawn —
  the dB value, the phase, the delay. This is what the eye reads off the curve.

The distinction matters near a deep null, where two adjacent samples are nearly
equal and opposite: their complex average is far below either of them, so
interpolating the complex value would put the marker tens of dB below the
visible curve. Interpolating the plotted quantity agrees with both the curve
and the data table.

An interval containing a ±180° phase wrap has no meaningful value in between,
so the nearer sample is returned and such intervals are never reported as level
crossings.

---

## Warnings and Error Handling

Parsing problems raise a dialog naming the cause. Non-fatal issues are
collected and shown together after a successful load:

- extension and `[Number of Ports]` disagree
- `[Two-Port Data Order]` missing
- `[Reference]` lists fewer values than there are ports
- `[Number of Frequencies]` does not match the data
- incomplete data at the end of the file
- `[Mixed-Mode Order]` entry count wrong
- the two loaded files disagree in parameter type, port count or mixed-mode
  status

Invalid entries are rejected without disturbing the plot: a bad marker
specification puts a message in red next to the marker row naming the slot, a
bad Q or VSWR list turns that box's text red, and a bad numeric field rings the
bell and restores the previous value.

---

## Limitations

- Noise parameters are parsed past but not displayed.
- Mixed-mode files cannot be re-terminated; the transformation is defined for
  single-ended ports.
- Y, Z, H and G files can be listed and plotted on Cartesian axes but not on
  the Smith chart, and cannot be re-terminated.
- Terminations are a resistance with an optional parallel capacitance.
  Inductive or frequency-dependent terminations are not provided.
- Two files at a time.
- The settings file stores colours only.

---

## Troubleshooting

**"Version 1 files need a .sNp extension"** — a Version 1 file must be named
`.s2p`, `.s4p` and so on. If the file has a `[Version] 2.0` line, check that it
is the first non-comment line.

**"Could not determine number of ports"** — same cause; add the correct
extension or the Version 2 keywords.

**The Smith chart says it needs S-parameters** — the option line declares `Y`,
`Z`, `H` or `G`. Use the Cartesian or Data Table view.

**Group delay shows large spikes** — switch **Remove null phase jumps** on, or
widen the aperture.

**A marker sits far off the curve** — check which trace placed it. A marker
reads the trace named in its specification, which need not be one of the
plotted parameters; the defining-parameter column in the readout table shows
that trace's value explicitly.

**Table and plot disagree** — if two files are loaded, the table has
interpolated B onto A's frequencies while the plot has not. The status line
says when this is happening.

**Colours are not remembered** — a warning appeared on the first change if
`~/.touchstone_viewer.json` could not be written. Check the permissions on your
home directory.

---

## Example Version 2 File

```
[Version] 2.0
! A 2-port example with per-port references
# MHz S MA R 50
[Number of Ports] 2
[Two-Port Data Order] 21_12
[Number of Frequencies] 3
[Reference] 50 75
[Network Data]
100   0.95 -10   0.05  80   0.05  80   0.90 -15
200   0.90 -20   0.10  70   0.10  70   0.85 -25
300   0.85 -30   0.15  60   0.15  60   0.80 -35
[End]
```

---

## License

Copyright (C) 2026 Raymond E. Anderson

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with
this program. If not, see <https://www.gnu.org/licenses/>.
