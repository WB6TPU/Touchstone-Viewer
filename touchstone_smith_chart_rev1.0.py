# touchstone_viewer.py
# Rev 1.0   2026-11-11
#
# Developed by Ray Anderson WB6TPU with assistance from Claude.ai
# wb6tpu@gmail.com
#
#
#     Copyright (C) 2026  Raymond E. Anderson
#
#     This program is free software: you can redistribute it and/or modify
#     it under the terms of the GNU General Public License as published by
#     the Free Software Foundation, either version 3 of the License, or
#     (at your option) any later version.
#
#     This program is distributed in the hope that it will be useful,
#     but WITHOUT ANY WARRANTY; without even the implied warranty of
#     MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#     GNU General Public License for more details.
#
#     You should have received a copy of the GNU General Public License
#     along with this program.  If not, see <https://www.gnu.org/licenses/>.

import csv
import json
import os
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser

import numpy as np
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import (FuncFormatter, LogLocator, MaxNLocator,
                               NullFormatter)
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk


class TouchstoneReader:
    """
    Read Touchstone network parameter files.

    Version 1.x : .sNp files, port count taken from the file extension.
    Version 2.x : files beginning with [Version] 2.0 (any extension, e.g. .ts),
                  supporting [Number of Ports], [Two-Port Data Order],
                  [Number of Frequencies], [Reference], [Matrix Format],
                  [Mixed-Mode Order], [Network Data], [Noise Data],
                  [Begin/End Information] and [End].
    """

    FREQ_MULT = {'HZ': 1.0, 'KHZ': 1e3, 'MHZ': 1e6, 'GHZ': 1e9}

    def __init__(self, filename):
        self.filename = filename
        self.version = 1.0
        self.num_ports = None
        # Defaults used when the option line omits a field
        self.freq_unit = 'GHZ'
        self.param_type = 'S'
        self.format = 'MA'
        self.z0 = 50.0
        # Version 2 settings
        self.port_refs = None
        self.two_port_order_21_12 = True      # Version 1 order is always 21_12
        self.two_port_order_given = False
        self.matrix_format = 'FULL'
        self.num_freqs = None
        self.mixed_mode_order = None

        self.warnings = []
        self.freq = np.array([])
        self.data = {}
        self.param_grid = []                  # names laid out as the N x N matrix
        self.ref_impedances = []

        self._parse()

    # ---------------- helpers ----------------
    @staticmethod
    def _ports_from_extension(filename):
        match = re.search(r'\.s(\d+)p$', filename.lower())
        return int(match.group(1)) if match else None

    def _parse_option_line(self, line):
        """Parse '# <freq unit> <param> <format> R <z0>' (any order, any subset)"""
        tokens = line[1:].upper().split()
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in self.FREQ_MULT:
                self.freq_unit = tok
            elif tok in ('S', 'Y', 'Z', 'H', 'G'):
                self.param_type = tok
            elif tok in ('DB', 'MA', 'RI'):
                self.format = tok
            elif tok == 'R' and i + 1 < len(tokens):
                self.z0 = float(tokens[i + 1])
                i += 1
            i += 1

    def _handle_keyword(self, kw, arg):
        """Process a Version 2 [Keyword]; returns the new file section, if any"""
        if kw == 'version':
            self.version = float(arg.split()[0])
        elif kw == 'number of ports':
            self.num_ports = int(arg.split()[0])
        elif kw == 'two-port data order':
            order = arg.split()[0] if arg else ''
            if order not in ('12_21', '21_12'):
                raise ValueError(f"Invalid [Two-Port Data Order]: '{arg}'")
            self.two_port_order_21_12 = order == '21_12'
            self.two_port_order_given = True
        elif kw == 'number of frequencies':
            self.num_freqs = int(arg.split()[0])
        elif kw == 'reference':
            self.port_refs = [float(v) for v in arg.split()]
        elif kw == 'matrix format':
            fmt = arg.split()[0].upper() if arg else 'FULL'
            if fmt not in ('FULL', 'LOWER', 'UPPER'):
                raise ValueError(f"Invalid [Matrix Format]: '{arg}'")
            self.matrix_format = fmt
        elif kw == 'mixed-mode order':
            self.mixed_mode_order = arg.split()
        elif kw == 'network data':
            return 'network'
        elif kw == 'noise data':
            return 'noise'
        elif kw == 'end':
            return 'end'
        # Other keywords (e.g. [Number of Noise Frequencies]) need no action
        return None

    def mixed_mode_labels(self):
        """Convert entries like D2,1 / C2,1 / S5 into (type, index) labels"""
        labels, pair_index = [], {}
        for entry in self.mixed_mode_order:
            mode = entry[0].upper()
            ports = tuple(sorted(entry[1:].split(',')))
            if mode in ('D', 'C'):
                if ports not in pair_index:
                    pair_index[ports] = len(pair_index) + 1
                labels.append((mode, pair_index[ports]))
            else:
                labels.append(('S', int(ports[0])))
        return labels

    # ---------------- main parser ----------------
    def _parse(self):
        with open(self.filename, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()

        data_lines = []
        section = None           # None, 'network', 'noise', 'end'
        option_found = False
        in_info = False
        ref_open = False         # [Reference] values may continue on later lines

        for raw in lines:
            line = raw.split('!', 1)[0].strip()
            if not line:
                continue

            if in_info:
                if line.lower().replace(' ', '').startswith('[endinformation]'):
                    in_info = False
                continue

            if line.startswith('['):
                close = line.find(']')
                if close < 0:
                    raise ValueError(f"Malformed keyword line: {line}")
                kw = ' '.join(line[1:close].lower().split())
                arg = line[close + 1:].strip()
                ref_open = kw == 'reference'

                if kw == 'begin information':
                    in_info = True
                    continue
                new_section = self._handle_keyword(kw, arg)
                if new_section:
                    section = new_section
                if section == 'end':
                    break
                continue

            if line.startswith('#'):
                ref_open = False
                if not option_found:
                    self._parse_option_line(line)
                    option_found = True
                continue

            values = [float(v) for v in line.split()]

            if self.version < 2:
                data_lines.append(values)          # Version 1: all numbers are data
            elif section == 'network':
                data_lines.append(values)
            elif ref_open and section is None:
                self.port_refs.extend(values)      # [Reference] continuation line
            # Version 2 noise data and anything else is skipped

        self._validate_header()
        self._build_data(data_lines)

    def _validate_header(self):
        ext_ports = self._ports_from_extension(self.filename)

        if self.version >= 2:
            if self.num_ports is None:
                raise ValueError("Version 2 file is missing the [Number of Ports] keyword")
            if ext_ports is not None and ext_ports != self.num_ports:
                self.warnings.append(
                    f"File extension suggests {ext_ports} ports, but "
                    f"[Number of Ports] is {self.num_ports}; using {self.num_ports}.")
            if self.num_ports == 2 and self.matrix_format == 'FULL' \
                    and not self.two_port_order_given:
                self.two_port_order_21_12 = False
                self.warnings.append("[Two-Port Data Order] missing; assuming 12_21.")
            if self.mixed_mode_order and len(self.mixed_mode_order) != self.num_ports:
                self.warnings.append("[Mixed-Mode Order] entry count doesn't match "
                                     "port count; using single-ended names.")
                self.mixed_mode_order = None
        else:
            if ext_ports is None:
                raise ValueError("Version 1 files need a .sNp extension (e.g. .s2p) "
                                 "to determine the number of ports")
            self.num_ports = ext_ports

        # Per-port reference impedances
        n = self.num_ports
        if self.port_refs:
            if len(self.port_refs) < n:
                self.warnings.append(
                    f"[Reference] lists {len(self.port_refs)} values for {n} ports; "
                    f"remaining ports use {self.z0:g} Ω.")
                self.port_refs += [self.z0] * (n - len(self.port_refs))
            self.ref_impedances = self.port_refs[:n]
        else:
            self.ref_impedances = [self.z0] * n

    def _build_data(self, data_lines):
        n = self.num_ports

        # Order in which matrix entries appear on each data point
        if self.matrix_format == 'LOWER':
            entries = [(r, c) for r in range(1, n + 1) for c in range(1, r + 1)]
        elif self.matrix_format == 'UPPER':
            entries = [(r, c) for r in range(1, n + 1) for c in range(r, n + 1)]
        elif n == 2 and self.two_port_order_21_12:
            entries = [(1, 1), (2, 1), (1, 2), (2, 2)]
        else:
            entries = [(r, c) for r in range(1, n + 1) for c in range(1, n + 1)]

        values_per_point = 1 + 2 * len(entries)
        points, buffer = [], []

        for values in data_lines:
            # Version 1: a new point whose frequency doesn't increase marks
            # the start of the noise parameter block
            if self.version < 2 and not buffer and points and values[0] <= points[-1][0]:
                break
            buffer.extend(values)
            while len(buffer) >= values_per_point:
                points.append(buffer[:values_per_point])
                buffer = buffer[values_per_point:]

        if not points:
            raise ValueError("No network data found in file")
        if buffer:
            self.warnings.append("Incomplete data at end of file was ignored.")
        if self.num_freqs is not None and self.num_freqs != len(points):
            self.warnings.append(f"[Number of Frequencies] is {self.num_freqs}, "
                                 f"but {len(points)} points were read.")

        vals = np.array(points)
        self.freq = vals[:, 0] * self.FREQ_MULT[self.freq_unit]

        pairs = vals[:, 1:].reshape(len(vals), len(entries), 2)
        a, b = pairs[..., 0], pairs[..., 1]
        if self.format == 'RI':
            cplx = a + 1j * b
        elif self.format == 'MA':
            cplx = a * np.exp(1j * np.deg2rad(b))
        else:  # DB
            cplx = 10 ** (a / 20) * np.exp(1j * np.deg2rad(b))

        # Assemble the full N x N matrix (mirroring Lower/Upper formats)
        matrix = np.zeros((len(vals), n, n), dtype=complex)
        for k, (r, c) in enumerate(entries):
            matrix[:, r - 1, c - 1] = cplx[:, k]
            if self.matrix_format != 'FULL' and r != c:
                matrix[:, c - 1, r - 1] = cplx[:, k]

        # Parameter names
        p = self.param_type
        mm = self.mixed_mode_labels() if self.mixed_mode_order else None
        sep = ',' if n > 9 else ''
        self.param_grid = []
        for r in range(n):
            row = []
            for c in range(n):
                if mm:
                    (tr, nr), (tc, nc) = mm[r], mm[c]
                    name = f'{p}{tr}{tc}{nr}{sep}{nc}'
                else:
                    name = f'{p}{r + 1}{sep}{c + 1}'
                self.data[name] = matrix[:, r, c]
                row.append(name)
            self.param_grid.append(row)


# ---------------- scaling helpers ----------------
def freq_scale(fmax):
    """Pick a convenient display unit for the frequency axis"""
    if fmax >= 1e9:
        return 1e9, 'GHz'
    if fmax >= 1e6:
        return 1e6, 'MHz'
    if fmax >= 1e3:
        return 1e3, 'kHz'
    return 1.0, 'Hz'


def time_scale(tmax):
    """Pick a convenient display unit for group delay"""
    for scale, unit in ((1.0, 's'), (1e-3, 'ms'), (1e-6, 'µs'),
                        (1e-9, 'ns'), (1e-12, 'ps')):
        if tmax >= scale:
            return scale, unit
    return 1e-12, 'ps'


def nice_ceil(x):
    """Smallest value in the 1-2-5 sequence that is >= x"""
    if not np.isfinite(x) or x <= 0:
        return 1.0
    e = 10.0 ** np.floor(np.log10(x))
    for m in (1, 2, 5, 10):
        if m * e >= x * (1 - 1e-9):
            return m * e
    return 10 * e


def step_125(value, larger):
    """Next larger/smaller value in the 1-2-5 sequence"""
    e = 10.0 ** np.floor(np.log10(value))
    m = value / e
    if larger:
        for s in (1, 2, 5, 10):
            if s > m * (1 + 1e-9):
                return s * e
        return 20 * e
    for s in (5, 2, 1, 0.5):
        if s < m * (1 - 1e-9):
            return s * e
    return 0.5 * e


# ---------------- markers ----------------
MAX_MARKERS = 6
MARKER_COLORS = ('#111111', '#e07b00', '#8e44ad', '#00838f', '#c2185b', '#5d6d00')
LEVEL_QUANTITIES = ('dB', 'deg')

_NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
_FREQ_SPEC = re.compile(rf"^\s*({_NUM})\s*([kKMG]?)\s*(?:Hz|hz|HZ)?\s*$")
_LEVEL_SPEC = re.compile(
    rf"^\s*([A-Za-z]+[0-9,]*)\s*(?:\[\s*([A-Ba-b])\s*\])?\s*(dB|db|DB|deg|DEG|°)?"
    rf"\s*[=@]\s*({_NUM})\s*(?:dB|db|DB|deg|DEG|°)?\s*(?:[:#]\s*(\d+))?\s*$")
_PREFIX = {'': None, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9}


class MarkerError(ValueError):
    pass


def parse_marker_spec(text, unit_scale):
    """
    Parse one marker entry.

    A bare number is a frequency in the plot's unit; 145M and 2.4 GHz work too.
    A level entry is '<parameter>[file] <quantity> = <level> [: n]', e.g.
    'S21=-3', 'S11 = -20:2', 'S21[B] deg = 90'.  The quantity defaults to dB.

    Returns {'kind': 'freq', 'f': Hz} or
            {'kind': 'level', 'param', 'tag', 'qty', 'level', 'n'}
    """
    txt = str(text).strip()
    m = _FREQ_SPEC.match(txt)
    if m:
        scale = _PREFIX[m.group(2)] or unit_scale
        f = float(m.group(1)) * scale
        if not f > 0:
            raise MarkerError("frequency must be positive")
        return {'kind': 'freq', 'f': f}

    m = _LEVEL_SPEC.match(txt)
    if not m:
        raise MarkerError(f"'{txt}' is neither a frequency nor a level such as S21=-3")
    qty = (m.group(3) or 'dB').lower()
    qty = 'deg' if qty in ('deg', '°') else 'dB'
    n = int(m.group(5)) if m.group(5) else None
    if n is not None and n < 1:
        raise MarkerError("the crossing number after ':' starts at 1")
    return {'kind': 'level', 'param': m.group(1).upper(),
            'tag': (m.group(2) or '').upper() or None,
            'qty': qty, 'level': float(m.group(4)), 'n': n}


def level_crossings(freq, y, level, wrapped=False):
    """
    Frequencies where the sampled trace y(freq) crosses ``level``, found by
    linear interpolation between points.  ``wrapped`` skips intervals that
    jump by more than 180 (a +/-180 deg phase wrap, not a real crossing).
    """
    d = np.asarray(y, dtype=float) - level
    f = np.asarray(freq, dtype=float)
    out = []
    for i in range(len(f) - 1):
        a, b = d[i], d[i + 1]
        if not (np.isfinite(a) and np.isfinite(b)):
            continue
        if wrapped and abs(b - a) > 180:
            continue
        if a == 0:
            out.append(float(f[i]))
        elif a * b < 0:
            t = a / (a - b)
            out.append(float(f[i] + t * (f[i + 1] - f[i])))
    if len(d) and d[-1] == 0:
        out.append(float(f[-1]))
    return out


def interp_complex(s, freq, f):
    """Linear interpolation of a complex trace; NaN outside the data"""
    re_ = np.interp(f, freq, s.real, left=np.nan, right=np.nan)
    im_ = np.interp(f, freq, s.imag, left=np.nan, right=np.nan)
    return complex(re_, im_)


def interp_trace(freq, y, f, wrapped=False):
    """
    Value of a sampled trace at f, interpolated the way the plot draws it:
    linearly between adjacent samples of the plotted quantity.

    This is what the eye reads off the curve.  Interpolating the complex
    value instead would disagree with the plot near a deep null, where two
    adjacent samples are nearly equal and opposite and their average is far
    below either of them.

    ``wrapped`` (+/-180 deg phase): an interval containing a wrap has no
    value in between, so the nearer sample is returned.
    """
    freq = np.asarray(freq, dtype=float)
    y = np.asarray(y, dtype=float)
    if f < freq[0] or f > freq[-1]:
        return float('nan')
    i = int(np.clip(np.searchsorted(freq, f), 1, len(freq) - 1))
    a, b = y[i - 1], y[i]
    if wrapped and abs(b - a) > 180:
        return float(a if (f - freq[i - 1]) <= (freq[i] - f) else b)
    return float(np.interp(f, freq, y))


# ---------------- colours and saved settings ----------------
Q_COLOR = '#9a3412'
VSWR_COLOR = '#1e3a8a'

# Smith chart grid colours (user-adjustable in Smith Chart Options)
DEFAULT_GRID_COLORS = {'Z': '#808080', 'Y': '#d62728'}
GRID_NAMES = {'Z': 'Impedance', 'Y': 'Admittance'}

# Cartesian grid colour (user-adjustable in Cartesian Options)
DEFAULT_CART_GRID = '#808080'

# Default trace colours, assigned to the parameters in matrix order
TRACE_COLOR_CYCLE = ('#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
                     '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf')

SETTINGS_FILE = os.path.join(os.path.expanduser('~'), '.touchstone_viewer.json')
SETTINGS_VERSION = 1
_HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')


def valid_color(value, fallback=None):
    """A '#rrggbb' string, or ``fallback`` when the value is not one"""
    return value if isinstance(value, str) and _HEX_COLOR.match(value) else fallback


def load_settings():
    """Saved settings, or {} when there is no readable settings file"""
    try:
        with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data):
    """Write the settings file; False if it could not be written"""
    try:
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, sort_keys=True)
        return True
    except OSError:
        return False


# ---------------- Smith chart grid ----------------
def _draw_grid_family(ax, t, admittance, color, label_radius):
    """
    Draw one family of Smith chart grid lines.

    The admittance grid is the impedance grid mirrored about the imaginary
    axis: constant-conductance circles and constant-susceptance arcs.
    """
    sx = -1 if admittance else 1
    style = dict(color=color, linewidth=0.6, alpha=0.7)

    # Constant-resistance (conductance) circles:
    # center (+/-r/(1+r), 0), radius 1/(1+r)
    for r in [0.2, 0.5, 1, 2, 5]:
        c, rad = r / (1 + r), 1 / (1 + r)
        ax.plot(sx * (c + rad * np.cos(t)), rad * np.sin(t), **style)
        edge = sx * (c - rad)
        ax.text(edge + 0.01 * sx, -0.02 if admittance else 0.02, f'{r:g}',
                fontsize=7, color=color, ha='left' if sx > 0 else 'right',
                va='top' if admittance else 'bottom')

    # Constant-reactance (susceptance) arcs: center (+/-1, 1/x), radius 1/|x|
    for x in [0.2, 0.5, 1, 2, 5]:
        for sign in (1, -1):
            rad = 1 / x
            px = 1 + rad * np.cos(t)
            py = sign * rad + rad * np.sin(t)
            inside = px ** 2 + py ** 2 <= 1.0001
            ax.plot(sx * np.where(inside, px, np.nan),
                    np.where(inside, py, np.nan), **style)
            g = (1j * sign * x - 1) / (1j * sign * x + 1)
            # On the admittance chart, an arc in the upper half is negative
            # (inductive) susceptance
            value = -sign * x if admittance else sign * x
            ax.text(label_radius * sx * g.real, label_radius * g.imag,
                    f'{value:+g}j', fontsize=7, color=color,
                    ha='center', va='center')


def draw_smith_grid(ax, mode='Z', colors=None):
    """
    Draw a Smith chart grid: 'Z' impedance, 'Y' admittance, 'ZY' both.

    ``colors`` is {'Z': colour, 'Y': colour}; each family is drawn in its own
    colour whether it is shown alone or together with the other.
    """
    colors = colors or DEFAULT_GRID_COLORS
    ax.set_aspect('equal')
    ax.set_xlim(-1.3, 1.3)
    ax.set_ylim(-1.3, 1.3)
    ax.axis('off')

    t = np.linspace(0, 2 * np.pi, 721)
    ax.plot(np.cos(t), np.sin(t), 'k', linewidth=1.5)
    axis_color = colors['Z'] if 'Z' in mode else colors['Y']
    ax.plot([-1, 1], [0, 0], color=axis_color, linewidth=0.6, alpha=0.7)

    both = mode == 'ZY'
    if 'Z' in mode:
        _draw_grid_family(ax, t, admittance=False, color=colors['Z'],
                          label_radius=1.1)
    if 'Y' in mode:
        _draw_grid_family(ax, t, admittance=True, color=colors['Y'],
                          label_radius=1.2 if both else 1.1)

    # Centre dot (Gamma = 0): a fixed landmark when the view is zoomed in
    ax.plot([0], [0], marker='o', markersize=3.5, color='black', zorder=5)


def q_arc(q, upper=True, n=200):
    """
    Reflection coefficients of the constant-Q contour |X|/R = q.

    Every impedance R(1 +/- jq) lies on a circle through Gamma = +/-1 with
    centre (0, -/+1/q) and radius sqrt(1 + 1/q^2); the part inside the unit
    circle is an arc.  Q is scale-invariant, so the contour does not depend
    on Z0.
    """
    cy = -1.0 / q
    rad = np.hypot(1.0, 1.0 / q)
    a0 = np.arctan2(-cy, 1.0)             # angle of Gamma = +1 from the centre
    a1 = np.pi - a0                       # angle of Gamma = -1
    t = np.linspace(a0, a1, n)
    g = rad * np.cos(t) + 1j * (cy + rad * np.sin(t))
    return g if upper else np.conj(g)


def vswr_circle(s, n=361):
    """Reflection coefficients of constant VSWR: |Gamma| = (S-1)/(S+1)"""
    rho = (s - 1) / (s + 1)
    return rho * np.exp(1j * np.linspace(0, 2 * np.pi, n))


def parse_value_list(text, minimum=0.0, max_n=8):
    """'1.5, 2 3' -> [1.5, 2.0, 3.0]; [] if blank; None if any entry is bad"""
    out = []
    for tok in text.replace(';', ',').replace(',', ' ').split():
        try:
            v = float(tok)
        except ValueError:
            return None
        if not (v > minimum and np.isfinite(v)):
            return None
        out.append(v)
    return out[:max_n]


# ---------------- network renormalization ----------------
def renormalize(S, old_refs, new_refs):
    """
    Renormalize an S-matrix array (points, n, n) from real reference
    impedances old_refs to new_refs (power waves):

        S' = K (S - G)(I - G S)^-1 K^-1
        G_k = (Z'_k - Z_k)/(Z'_k + Z_k),  K_k = (Z_k + Z'_k)/(2 sqrt(Z_k Z'_k))
    """
    old = np.asarray(old_refs, dtype=float)
    new = np.asarray(new_refs, dtype=float)
    n = len(old)
    G = np.diag((new - old) / (new + old))
    k = (old + new) / (2 * np.sqrt(old * new))
    X = (S - G) @ np.linalg.inv(np.eye(n) - G @ S)
    return X * k[:, None] / k[None, :]


def embed_shunt_c(S, freq, refs, caps):
    """
    Place a shunt capacitor at each port (reference R_k). Each capacitor is
    a 2-port adapter with, for y = j*w*C_k*R_k:
        A11 = A22 = -y/(2+y),   A12 = A21 = 2/(2+y)
    and the combined network is
        S' = A11 + A12 S (I - A22 S)^-1 A21
    """
    n = S.shape[-1]
    y = 1j * 2 * np.pi * freq[:, None] * np.asarray(caps)[None, :] \
        * np.asarray(refs)[None, :]
    a_ref = -y / (2 + y)
    a_tr = 2 / (2 + y)
    eye = np.eye(n)
    inner = np.linalg.inv(eye - a_ref[:, :, None] * S)
    return a_ref[:, :, None] * eye + (a_tr[:, :, None] * S) @ inner * a_tr[:, None, :]


class HomeToolbar(NavigationToolbar2Tk):
    """Matplotlib toolbar whose Home button calls an application callback"""

    def __init__(self, canvas, window, on_home):
        self._on_home = on_home
        super().__init__(canvas, window)

    def home(self, *args):
        self._on_home()


TAGS = ('A', 'B')
TAG_STYLE = {'A': '-', 'B': '--'}


class TouchstoneGUI:
    """Main GUI application"""

    def __init__(self, root):
        self.root = root
        self.root.title("Touchstone S-Parameter Viewer")
        self.root.geometry("1320x980")

        self.ds = {'A': None, 'B': None}      # TouchstoneReader per slot
        self.param_vars = {}
        self.param_pos = {}                   # parameter name -> (row, col)
        self.trace_swatches = {}
        self._settings_warned = False

        # Colours, restored from the settings file when it exists
        cfg = load_settings()
        saved_grid = cfg.get('grid_colors') or {}
        self.grid_colors = {k: valid_color(saved_grid.get(k), v)
                            for k, v in DEFAULT_GRID_COLORS.items()}
        self.cart_grid_color = valid_color(cfg.get('cart_grid_color'),
                                           DEFAULT_CART_GRID)
        self.trace_colors = {k: valid_color(v)
                             for k, v in (cfg.get('trace_colors') or {}).items()
                             if valid_color(v)}

        # Port terminations (shared by both files)
        self.term = []
        self.term_c = []
        self._net_cache = {}
        self.term_port = tk.StringVar(value='All')
        self.term_value = tk.StringVar(value='')
        self.term_c_value = tk.StringVar(value='')
        self.wheel_target = tk.StringVar(value='R')

        # View settings
        self.plot_type = tk.StringVar(value='smith')
        self.smith_mode = tk.StringVar(value='Z')
        self.show_q = tk.BooleanVar(value=False)
        self.q_values = tk.StringVar(value='2')
        self.show_vswr = tk.BooleanVar(value=False)
        self.vswr_values = tk.StringVar(value='2')
        self.cart_quantity = tk.StringVar(value='mag')
        self.mag_scale = tk.StringVar(value='db')
        self.unwrap_phase = tk.BooleanVar(value=False)
        self.gd_aperture = tk.StringVar(value='1')
        self.gd_null_fix = tk.BooleanVar(value=True)
        self.log_freq = tk.BooleanVar(value=False)
        self.table_format = tk.StringVar(value='db')
        self.table_gd = tk.BooleanVar(value=False)
        self.table_delta = tk.BooleanVar(value=False)

        # Markers
        self.marker_text = [tk.StringVar(value='') for _ in range(MAX_MARKERS)]
        self.level_trace = tk.StringVar(value='')
        self.level_qty = tk.StringVar(value='dB')
        self.level_value = tk.StringVar(value='-3')
        self.marker_msg = tk.StringVar(value='')

        # Vertical scale (per quantity)
        self.yscale = {}
        self._yscale_owner = None
        self.ys_div = tk.StringVar(value='')
        self.ys_center = tk.StringVar(value='')

        self._readout_z0 = 50.0

        self._build_ui()
        self._on_plot_type_change()

    # ================= UI construction =================
    def _build_ui(self):
        controls = ttk.Frame(self.root, padding=10)
        controls.pack(side=tk.LEFT, fill=tk.Y)
        small = ('TkDefaultFont', 8)

        # ---- Files ----
        files_frame = ttk.LabelFrame(controls, text="Files", padding=8)
        files_frame.pack(fill=tk.X, pady=(0, 4))
        self.file_labels = {}
        for tag in TAGS:
            row = ttk.Frame(files_frame)
            row.pack(fill=tk.X, pady=(0 if tag == 'A' else 6, 0))
            style = '———' if tag == 'A' else '– – –'
            ttk.Button(row, text=f"Load {tag}", width=8,
                       command=lambda t=tag: self.load_file(t)).pack(side=tk.LEFT)
            ttk.Label(row, text=style, foreground='gray',
                      font=small).pack(side=tk.LEFT, padx=(6, 0))
            if tag == 'B':
                ttk.Button(row, text="Clear", width=6,
                           command=self.clear_b).pack(side=tk.RIGHT)
            lbl = ttk.Label(files_frame, text="(none)", wraplength=215,
                            foreground='gray')
            lbl.pack(fill=tk.X)
            self.file_labels[tag] = lbl

        # ---- View ----
        view_frame = ttk.LabelFrame(controls, text="View", padding=8)
        view_frame.pack(fill=tk.X, pady=4)
        for text, value in (("Smith Chart", 'smith'),
                            ("Cartesian (vs Frequency)", 'cartesian'),
                            ("Data Table", 'table')):
            ttk.Radiobutton(view_frame, text=text, value=value,
                            variable=self.plot_type,
                            command=self._on_plot_type_change).pack(anchor=tk.W)

        # ---- Parameters (checkbox + trace colour swatch) ----
        param_frame = ttk.LabelFrame(controls, text="Parameters", padding=8)
        param_frame.pack(fill=tk.X, pady=4)
        self.param_grid = ttk.Frame(param_frame)
        self.param_grid.pack(fill=tk.X)
        btns = ttk.Frame(param_frame)
        btns.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(btns, text="All", width=5,
                   command=lambda: self._select_all(True)).pack(side=tk.LEFT)
        ttk.Button(btns, text="None", width=5,
                   command=lambda: self._select_all(False)).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Reset colours", width=13,
                   command=self._reset_trace_colors).pack(side=tk.LEFT)
        ttk.Label(param_frame, text="Click a swatch to set that trace's colour",
                  foreground='gray', font=small, wraplength=215).pack(anchor=tk.W,
                                                                      pady=(3, 0))

        # ---- Port terminations ----
        term_frame = ttk.LabelFrame(controls, text="Port Terminations", padding=8)
        term_frame.pack(fill=tk.X, pady=4)
        row1 = ttk.Frame(term_frame)
        row1.pack(anchor=tk.W)
        ttk.Label(row1, text="Port:").pack(side=tk.LEFT)
        self.term_combo = ttk.Combobox(row1, textvariable=self.term_port,
                                       values=['All'], width=5, state='readonly')
        self.term_combo.pack(side=tk.LEFT, padx=4)
        self.term_combo.bind('<<ComboboxSelected>>',
                             lambda e: self._refresh_term_widgets())
        self.term_reset = ttk.Button(row1, text="File", width=5,
                                     command=self._reset_term)
        self.term_reset.pack(side=tk.LEFT, padx=(6, 0))

        rc_grid = ttk.Frame(term_frame)
        rc_grid.pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(rc_grid, text="R (Ω):").grid(row=0, column=0, sticky=tk.W)
        self.term_entry = ttk.Entry(rc_grid, textvariable=self.term_value, width=9)
        self.term_entry.grid(row=0, column=1, padx=4)
        ttk.Label(rc_grid, text="∥ C (pF):").grid(row=1, column=0, sticky=tk.W,
                                                       pady=(2, 0))
        self.term_c_entry = ttk.Entry(rc_grid, textvariable=self.term_c_value, width=9)
        self.term_c_entry.grid(row=1, column=1, padx=4, pady=(2, 0))
        for entry in (self.term_entry, self.term_c_entry):
            entry.bind('<Return>', self._apply_term_entry)
            entry.bind('<FocusOut>', self._apply_term_entry)

        wheel_row = ttk.Frame(term_frame)
        wheel_row.pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(wheel_row, text="Wheel adjusts:").pack(side=tk.LEFT)
        self.wheel_r = ttk.Radiobutton(wheel_row, text="R", value='R',
                                       variable=self.wheel_target)
        self.wheel_r.pack(side=tk.LEFT, padx=(4, 0))
        self.wheel_c = ttk.Radiobutton(wheel_row, text="C", value='C',
                                       variable=self.wheel_target)
        self.wheel_c.pack(side=tk.LEFT, padx=(4, 0))

        self.term_label = ttk.Label(term_frame, text="—", wraplength=215)
        self.term_label.pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(term_frame, text="Ctrl+wheel: adjust   Ctrl+Shift+wheel: fine",
                  foreground='gray', font=small).pack(anchor=tk.W)
        self.term_widgets = [self.term_combo, self.term_reset, self.term_entry,
                             self.term_c_entry, self.wheel_r, self.wheel_c]

        # ---- View-specific options (only the active view's panel is shown) ----
        self.options_container = ttk.Frame(controls)
        self.options_container.pack(fill=tk.X)

        # Smith chart options
        self.smith_frame = ttk.LabelFrame(self.options_container,
                                          text="Smith Chart Options", padding=8)
        mode_row = ttk.Frame(self.smith_frame)
        mode_row.pack(anchor=tk.W)
        for text, value in (("Impedance", 'Z'), ("Admittance", 'Y'), ("Both", 'ZY')):
            ttk.Radiobutton(mode_row, text=text, value=value, variable=self.smith_mode,
                            command=self.plot_data).pack(side=tk.LEFT, padx=(0, 6))

        # Grid colours
        ttk.Separator(self.smith_frame).pack(fill=tk.X, pady=6)
        ttk.Label(self.smith_frame, text="Grid line colours",
                  foreground='gray', font=small).pack(anchor=tk.W)
        col_grid = ttk.Frame(self.smith_frame)
        col_grid.pack(anchor=tk.W, pady=(2, 0))
        self.color_swatches = {}
        for r, key in enumerate(('Z', 'Y')):
            ttk.Label(col_grid, text=f"{GRID_NAMES[key]}:").grid(
                row=r, column=0, sticky=tk.W, pady=(0 if r == 0 else 3, 0))
            sw = tk.Label(col_grid, text='   ', bg=self.grid_colors[key],
                          relief=tk.RAISED, bd=2, cursor='hand2', width=4)
            sw.grid(row=r, column=1, sticky=tk.W, padx=(6, 0),
                    pady=(0 if r == 0 else 3, 0))
            sw.bind('<Button-1>', lambda e, k=key: self._pick_grid_color(k))
            self.color_swatches[key] = sw
        ttk.Button(col_grid, text="Reset", width=6,
                   command=self._reset_grid_colors).grid(row=0, column=2, rowspan=2,
                                                         padx=(8, 0))

        # Overlays
        ttk.Separator(self.smith_frame).pack(fill=tk.X, pady=6)
        ttk.Label(self.smith_frame, text="Overlays", foreground='gray',
                  font=small).pack(anchor=tk.W)

        ov = ttk.Frame(self.smith_frame)
        ov.pack(anchor=tk.W, pady=(2, 0))
        ttk.Checkbutton(ov, text="Constant-Q arcs", variable=self.show_q,
                        command=self._overlay_toggled).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(ov, text="Q =").grid(row=0, column=1, sticky=tk.E, padx=(6, 2))
        self.q_entry = ttk.Entry(ov, textvariable=self.q_values, width=10)
        self.q_entry.grid(row=0, column=2, sticky=tk.W)
        ttk.Checkbutton(ov, text="VSWR circles", variable=self.show_vswr,
                        command=self._overlay_toggled).grid(row=1, column=0, sticky=tk.W,
                                                            pady=(3, 0))
        ttk.Label(ov, text="VSWR =").grid(row=1, column=1, sticky=tk.E, padx=(6, 2),
                                          pady=(3, 0))
        self.vswr_entry = ttk.Entry(ov, textvariable=self.vswr_values, width=10)
        self.vswr_entry.grid(row=1, column=2, sticky=tk.W, pady=(3, 0))
        for entry in (self.q_entry, self.vswr_entry):
            entry.bind('<Return>', lambda e: self.plot_data())
            entry.bind('<FocusOut>', lambda e: self.plot_data())
        ttk.Label(self.smith_frame,
                  text="One or more values, separated by commas or spaces",
                  foreground='gray', font=small, wraplength=215).pack(anchor=tk.W,
                                                                      pady=(3, 0))
        ttk.Label(self.smith_frame, text="Wheel over chart: adjust termination",
                  foreground='gray', font=small).pack(anchor=tk.W, pady=(4, 0))

        # Cartesian options
        self.cart_frame = ttk.LabelFrame(self.options_container,
                                         text="Cartesian Options", padding=8)
        for text, value in (("Magnitude", 'mag'), ("Phase", 'phase'),
                            ("Group Delay", 'gd')):
            ttk.Radiobutton(self.cart_frame, text=text, value=value,
                            variable=self.cart_quantity,
                            command=self._on_plot_type_change).pack(anchor=tk.W)
        ttk.Separator(self.cart_frame).pack(fill=tk.X, pady=6)

        scale_row = ttk.Frame(self.cart_frame)
        scale_row.pack(anchor=tk.W)
        self.db_radio = ttk.Radiobutton(scale_row, text="dB", value='db',
                                        variable=self.mag_scale, command=self.plot_data)
        self.db_radio.pack(side=tk.LEFT)
        self.lin_radio = ttk.Radiobutton(scale_row, text="Linear", value='linear',
                                         variable=self.mag_scale, command=self.plot_data)
        self.lin_radio.pack(side=tk.LEFT, padx=(8, 0))

        self.unwrap_check = ttk.Checkbutton(self.cart_frame, text="Unwrap phase",
                                            variable=self.unwrap_phase,
                                            command=self.plot_data)
        self.unwrap_check.pack(anchor=tk.W, pady=(4, 0))

        self.cart_ap_widgets = self._aperture_row(self.cart_frame)

        ttk.Separator(self.cart_frame).pack(fill=tk.X, pady=6)
        ttk.Checkbutton(self.cart_frame, text="Log frequency axis",
                        variable=self.log_freq,
                        command=self.plot_data).pack(anchor=tk.W)

        # Grid colour (trace colours live in the Parameters panel)
        grid_row = ttk.Frame(self.cart_frame)
        grid_row.pack(anchor=tk.W, pady=(5, 0))
        ttk.Label(grid_row, text="Grid colour:").pack(side=tk.LEFT)
        self.cart_grid_swatch = tk.Label(grid_row, text='   ',
                                         bg=self.cart_grid_color, relief=tk.RAISED,
                                         bd=2, cursor='hand2', width=4)
        self.cart_grid_swatch.pack(side=tk.LEFT, padx=(6, 0))
        self.cart_grid_swatch.bind('<Button-1>',
                                   lambda e: self._pick_cart_grid_color())
        ttk.Button(grid_row, text="Reset", width=6,
                   command=self._reset_cart_grid_color).pack(side=tk.LEFT, padx=(8, 0))

        # Vertical scale: fixed 10 divisions, adjustable scale/div and center
        ttk.Separator(self.cart_frame).pack(fill=tk.X, pady=6)
        ys_grid = ttk.Frame(self.cart_frame)
        ys_grid.pack(anchor=tk.W)
        ttk.Label(ys_grid, text="Scale/div:").grid(row=0, column=0, sticky=tk.W)
        ys_div_entry = ttk.Entry(ys_grid, textvariable=self.ys_div, width=8)
        ys_div_entry.grid(row=0, column=1, padx=4)
        self.ys_unit_label = ttk.Label(ys_grid, text="", width=4)
        self.ys_unit_label.grid(row=0, column=2, sticky=tk.W)
        ttk.Button(ys_grid, text="Auto", width=5,
                   command=self._on_ys_auto).grid(row=0, column=3, rowspan=2, padx=(4, 0))
        ttk.Label(ys_grid, text="Center:").grid(row=1, column=0, sticky=tk.W, pady=(2, 0))
        ys_center_entry = ttk.Entry(ys_grid, textvariable=self.ys_center, width=8)
        ys_center_entry.grid(row=1, column=1, padx=4, pady=(2, 0))
        self.ys_center_unit = ttk.Label(ys_grid, text="", width=4)
        self.ys_center_unit.grid(row=1, column=2, sticky=tk.W)
        for entry in (ys_div_entry, ys_center_entry):
            entry.bind('<Return>', self._on_ys_entry)
            entry.bind('<FocusOut>', self._on_ys_entry)
        ttk.Label(self.cart_frame, text="Wheel: scale/div   Shift+wheel: shift",
                  foreground='gray', font=small).pack(anchor=tk.W, pady=(4, 0))

        # Table options
        self.table_opts = ttk.LabelFrame(self.options_container,
                                         text="Table Options", padding=8)
        for text, value in (("dB / Angle", 'db'),
                            ("Magnitude / Angle", 'ma'),
                            ("Real / Imaginary", 'ri')):
            ttk.Radiobutton(self.table_opts, text=text, value=value,
                            variable=self.table_format,
                            command=self.plot_data).pack(anchor=tk.W)
        ttk.Checkbutton(self.table_opts, text="Include group delay",
                        variable=self.table_gd,
                        command=self._on_plot_type_change).pack(anchor=tk.W, pady=(6, 0))
        self.table_ap_widgets = self._aperture_row(self.table_opts)
        self.delta_check = ttk.Checkbutton(self.table_opts,
                                           text="Add A − B difference columns",
                                           variable=self.table_delta,
                                           command=self.plot_data)
        self.delta_check.pack(anchor=tk.W, pady=(6, 0))
        ttk.Button(self.table_opts, text="Export CSV…",
                   command=self.export_csv).pack(fill=tk.X, pady=(6, 0))

        # ---- File info ----
        info_frame = ttk.LabelFrame(controls, text="File Info", padding=8)
        info_frame.pack(fill=tk.X, pady=4)
        self.info_label = ttk.Label(info_frame, text="—", justify=tk.LEFT,
                                    wraplength=215)
        self.info_label.pack(anchor=tk.W)

        # ---- Display area: chart or table ----
        display = ttk.Frame(self.root, padding=(0, 10, 10, 10))
        display.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.chart_frame = ttk.Frame(display)
        self.fig = Figure(figsize=(8, 7))
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.chart_frame)
        self.toolbar = HomeToolbar(self.canvas, self.chart_frame, self._on_home)
        self.toolbar.update()

        # Marker entries above the plot
        self._build_marker_ui(self.chart_frame)

        # Everything below the plot is packed BEFORE the canvas, so the
        # canvas (which expands) cannot squeeze it to zero height.
        self.readout_var = tk.StringVar(value='')
        ttk.Label(self.chart_frame, textvariable=self.readout_var, anchor=tk.W,
                  font=('TkDefaultFont', 10)).pack(side=tk.BOTTOM, fill=tk.X,
                                                   padx=6, pady=(2, 0))

        self.marker_panel = ttk.Frame(self.chart_frame)
        self.marker_panel.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 0))
        self.marker_tree = ttk.Treeview(self.marker_panel, show='headings', height=1)
        self.marker_hsb = ttk.Scrollbar(self.marker_panel, orient=tk.HORIZONTAL,
                                        command=self.marker_tree.xview)
        self.marker_tree.configure(xscrollcommand=self.marker_hsb.set)

        self.canvas.mpl_connect('motion_notify_event', self._on_motion)
        self.canvas.mpl_connect('axes_leave_event',
                                lambda e: self.readout_var.set(''))
        self.canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.table_frame = ttk.Frame(display)
        self.table_status = ttk.Label(self.table_frame, text="")
        self.table_status.grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 4))
        self.tree = ttk.Treeview(self.table_frame, show='headings', selectmode='extended')
        vsb = ttk.Scrollbar(self.table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        hsb = ttk.Scrollbar(self.table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=1, column=0, sticky='nsew')
        vsb.grid(row=1, column=1, sticky='ns')
        hsb.grid(row=2, column=0, sticky='ew')
        self.table_frame.rowconfigure(1, weight=1)
        self.table_frame.columnconfigure(0, weight=1)
        self.tree.tag_configure('odd', background='#f2f2f2')

        # Mouse wheel over the plot (Windows/macOS <MouseWheel>, X11 buttons 4/5)
        for seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.root.bind(seq, self._on_wheel, add='+')

    def _build_marker_ui(self, parent):
        """Two rows above the plot: the M1...M6 entries and the level helper"""
        frame = ttk.Frame(parent)
        frame.pack(side=tk.TOP, fill=tk.X, padx=4, pady=(0, 4))

        row1 = ttk.Frame(frame)
        row1.pack(fill=tk.X)
        ttk.Label(row1, text="Markers:").pack(side=tk.LEFT)
        self.marker_entries = []
        for k in range(MAX_MARKERS):
            tk.Label(row1, text=f"M{k + 1}", fg=MARKER_COLORS[k],
                     font=('TkDefaultFont', 9, 'bold')).pack(side=tk.LEFT, padx=(8, 2))
            e = ttk.Entry(row1, textvariable=self.marker_text[k], width=11)
            e.pack(side=tk.LEFT)
            e.bind('<Return>', lambda ev: self.plot_data())
            e.bind('<FocusOut>', lambda ev: self.plot_data())
            self.marker_entries.append(e)

        row2 = ttk.Frame(frame)
        row2.pack(fill=tk.X, pady=(3, 0))
        ttk.Label(row2, text="Level markers:").pack(side=tk.LEFT)
        self.level_combo = ttk.Combobox(row2, textvariable=self.level_trace,
                                        width=10, state='readonly', values=[])
        self.level_combo.pack(side=tk.LEFT, padx=(4, 0))
        self.qty_combo = ttk.Combobox(row2, textvariable=self.level_qty, width=5,
                                      state='readonly', values=list(LEVEL_QUANTITIES))
        self.qty_combo.pack(side=tk.LEFT, padx=(4, 0))
        ttk.Label(row2, text="at").pack(side=tk.LEFT, padx=(4, 2))
        ttk.Entry(row2, textvariable=self.level_value, width=7).pack(side=tk.LEFT)
        ttk.Button(row2, text="Add", width=5,
                   command=self.add_level_markers).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(row2, text="Clear", width=6,
                   command=self.clear_markers).pack(side=tk.LEFT, padx=(4, 0))
        self.marker_msg_label = tk.Label(row2, textvariable=self.marker_msg,
                                         fg='#7b8794', anchor=tk.W)
        self.marker_msg_label.pack(side=tk.LEFT, padx=(10, 0), fill=tk.X, expand=True)
        self._marker_hint()

    def _aperture_row(self, parent):
        """
        Group delay aperture control and null-jump option (the Cartesian and
        Table panels share the same values)
        """
        row = ttk.Frame(parent)
        row.pack(anchor=tk.W, pady=(4, 0))
        label = ttk.Label(row, text="GD aperture (± pts):")
        label.pack(side=tk.LEFT)
        spin = ttk.Spinbox(row, from_=1, to=50, width=4,
                           textvariable=self.gd_aperture, command=self.plot_data)
        spin.pack(side=tk.LEFT, padx=(4, 0))
        spin.bind('<Return>', lambda e: self.plot_data())
        spin.bind('<FocusOut>', lambda e: self.plot_data())
        null_check = ttk.Checkbutton(parent, text="Remove null phase jumps",
                                     variable=self.gd_null_fix,
                                     command=self.plot_data)
        null_check.pack(anchor=tk.W, pady=(2, 0))
        return [label, spin, null_check]

    # ---------------- colours and settings ----------------
    def _save_settings(self):
        """Persist the colour choices; warn once if the file cannot be written"""
        ok = save_settings({'version': SETTINGS_VERSION,
                            'grid_colors': self.grid_colors,
                            'cart_grid_color': self.cart_grid_color,
                            'trace_colors': self.trace_colors})
        if not ok and not self._settings_warned:
            self._settings_warned = True
            messagebox.showwarning(
                "Settings",
                f"Colour settings could not be saved to\n{SETTINGS_FILE}\n\n"
                f"They will still apply for this session.")

    def _pick_grid_color(self, key):
        """Colour picker for one Smith chart grid family"""
        _, chosen = colorchooser.askcolor(
            color=self.grid_colors[key], parent=self.root,
            title=f"{GRID_NAMES[key]} grid line colour")
        if chosen:
            self.grid_colors[key] = chosen
            self.color_swatches[key].config(bg=chosen)
            self._save_settings()
            if self.plot_type.get() == 'smith':
                self.plot_data()

    def _reset_grid_colors(self):
        self.grid_colors = dict(DEFAULT_GRID_COLORS)
        for key, sw in self.color_swatches.items():
            sw.config(bg=self.grid_colors[key])
        self._save_settings()
        if self.plot_type.get() == 'smith':
            self.plot_data()

    def _pick_cart_grid_color(self):
        """Colour picker for the Cartesian plot's grid lines"""
        _, chosen = colorchooser.askcolor(
            color=self.cart_grid_color, parent=self.root,
            title="Cartesian grid line colour")
        if chosen:
            self.cart_grid_color = chosen
            self.cart_grid_swatch.config(bg=chosen)
            self._save_settings()
            if self.plot_type.get() == 'cartesian':
                self.plot_data()

    def _reset_cart_grid_color(self):
        self.cart_grid_color = DEFAULT_CART_GRID
        self.cart_grid_swatch.config(bg=self.cart_grid_color)
        self._save_settings()
        if self.plot_type.get() == 'cartesian':
            self.plot_data()

    def _pick_trace_color(self, name):
        """Colour picker for one parameter's trace (both plot views)"""
        _, chosen = colorchooser.askcolor(
            color=self.trace_colors.get(name, TRACE_COLOR_CYCLE[0]),
            parent=self.root, title=f"{name} trace colour")
        if chosen:
            self.trace_colors[name] = chosen
            if name in self.trace_swatches:
                self.trace_swatches[name].config(bg=chosen)
            self._save_settings()
            self.plot_data()

    def _param_rows(self):
        ts = max((self.ds[t] for t in self._loaded()),
                 key=lambda d: d.num_ports, default=None)
        return ts.param_grid if ts is not None else []

    def _default_trace_color(self, name):
        """The colour this parameter gets before the user changes it"""
        names = [n for row in self._param_rows() for n in row]
        i = names.index(name) if name in names else 0
        return TRACE_COLOR_CYCLE[i % len(TRACE_COLOR_CYCLE)]

    def _reset_trace_colors(self):
        """Default colours for the parameters of the loaded file(s)"""
        for name in list(self.trace_colors):
            self.trace_colors[name] = self._default_trace_color(name)
            if name in self.trace_swatches:
                self.trace_swatches[name].config(bg=self.trace_colors[name])
        self._save_settings()
        self.plot_data()

    def _overlay_toggled(self):
        self.q_entry.state(['!disabled'] if self.show_q.get() else ['disabled'])
        self.vswr_entry.state(['!disabled'] if self.show_vswr.get() else ['disabled'])
        self.plot_data()

    def _on_plot_type_change(self):
        view = self.plot_type.get()
        qty = self.cart_quantity.get()

        panels = {'smith': self.smith_frame, 'cartesian': self.cart_frame,
                  'table': self.table_opts}
        for name, panel in panels.items():
            if name == view:
                panel.pack(fill=tk.X, pady=4)
            else:
                panel.pack_forget()

        def state(enabled):
            return ['!disabled'] if enabled else ['disabled']

        for w in (self.db_radio, self.lin_radio):
            w.state(state(qty == 'mag'))
        self.unwrap_check.state(state(qty == 'phase'))
        for w in self.cart_ap_widgets:
            w.state(state(qty == 'gd'))
        for w in self.table_ap_widgets:
            w.state(state(self.table_gd.get()))
        self.delta_check.state(state(self.ds['B'] is not None))
        self.q_entry.state(state(self.show_q.get()))
        self.vswr_entry.state(state(self.show_vswr.get()))
        self.plot_data()

    def _show_view(self, view):
        if view == 'table':
            self.chart_frame.pack_forget()
            self.table_frame.pack(fill=tk.BOTH, expand=True)
        else:
            self.table_frame.pack_forget()
            self.chart_frame.pack(fill=tk.BOTH, expand=True)

    # ================= Datasets =================
    def _loaded(self):
        """Tags of the loaded files, in order"""
        return [t for t in TAGS if self.ds[t] is not None]

    def _primary(self):
        return self.ds['A'] or self.ds['B']

    def _build_param_checkboxes(self):
        """One cell per parameter: a checkbox plus its trace-colour swatch"""
        for w in self.param_grid.winfo_children():
            w.destroy()
        self.param_vars = {}
        self.param_pos = {}
        self.trace_swatches = {}

        grid = self._param_rows()
        if not grid:
            return

        defaults = {grid[r][0] for r in range(min(2, len(grid)))}
        i = 0
        for r, row in enumerate(grid):
            for c, name in enumerate(row):
                var = tk.BooleanVar(value=name in defaults)
                self.param_vars[name] = var
                self.param_pos[name] = (r, c)
                # keep any colour chosen before (this session or a saved one)
                self.trace_colors.setdefault(
                    name, TRACE_COLOR_CYCLE[i % len(TRACE_COLOR_CYCLE)])
                i += 1

                cell = ttk.Frame(self.param_grid)
                cell.grid(row=r, column=c, sticky=tk.W, padx=3, pady=1)
                ttk.Checkbutton(cell, text=name, variable=var,
                                command=self.plot_data).pack(side=tk.LEFT)
                sw = tk.Label(cell, text=' ', bg=self.trace_colors[name],
                              relief=tk.RAISED, bd=1, cursor='hand2', width=2)
                sw.pack(side=tk.LEFT, padx=(3, 0))
                sw.bind('<Button-1>', lambda e, n=name: self._pick_trace_color(n))
                self.trace_swatches[name] = sw

    def _select_all(self, value):
        for var in self.param_vars.values():
            var.set(value)
        self.plot_data()

    def _selected_params(self):
        return [p for p, v in self.param_vars.items() if v.get()]

    def _update_info(self):
        lines = []
        for tag in self._loaded():
            ts = self.ds[tag]
            scale, unit = freq_scale(ts.freq.max())
            refs = ts.ref_impedances
            ref_text = f"{refs[0]:g}" if len(set(refs)) == 1 else \
                ", ".join(f"{r:g}" for r in refs)
            text = (f"[{tag}] v{ts.version:g}, {ts.num_ports} ports, "
                    f"{len(ts.freq)} pts\n"
                    f"     {ts.freq[0] / scale:.4g} – "
                    f"{ts.freq[-1] / scale:.4g} {unit}"
                    f", {ts.param_type} ({ts.format})\n"
                    f"     file Z0: {ref_text} Ω")
            if ts.matrix_format != 'FULL':
                text += f", {ts.matrix_format.title()}"
            if ts.mixed_mode_order:
                text += ", mixed-mode"
            lines.append(text)
        self.info_label.config(text="\n".join(lines) if lines else "—")

    # ================= File loading =================
    def load_file(self, tag):
        if tag == 'B' and self.ds['A'] is None:
            messagebox.showinfo("Load file", "Load file A first.")
            return

        filename = filedialog.askopenfilename(
            title=f"Select Touchstone File ({tag})",
            filetypes=[("Touchstone files", "*.s*p *.ts"), ("All files", "*.*")])
        if not filename:
            return

        try:
            ts = TouchstoneReader(filename)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load file:\n{e}")
            return

        warnings = list(ts.warnings)
        if tag == 'B':
            a = self.ds['A']
            if ts.param_type != a.param_type:
                warnings.append(f"File B holds {ts.param_type}-parameters but file A "
                                f"holds {a.param_type}-parameters; comparison may be "
                                f"meaningless.")
            if ts.num_ports != a.num_ports:
                warnings.append(f"File A has {a.num_ports} ports and file B has "
                                f"{ts.num_ports}; only parameters present in both "
                                f"are compared.")
            if bool(ts.mixed_mode_order) != bool(a.mixed_mode_order):
                warnings.append("One file is mixed-mode and the other is not; "
                                "parameter names will not correspond.")

        self.ds[tag] = ts
        self.file_labels[tag].config(text=os.path.basename(filename),
                                     foreground='black')
        self._net_cache = {}

        if tag == 'A':
            # Terminations follow file A's references
            self.term = [float(z) for z in ts.ref_impedances]
            self.term_c = [0.0] * ts.num_ports
            self.term_combo['values'] = \
                ['All'] + [str(i) for i in range(1, ts.num_ports + 1)]
            self.term_port.set('All')

        self._build_param_checkboxes()
        self._refresh_term_widgets()
        self._update_info()
        self._update_level_choices()
        self._on_plot_type_change()

        if warnings:
            messagebox.showwarning("Loaded with warnings", "\n\n".join(warnings))

    def clear_b(self):
        if self.ds['B'] is None:
            return
        self.ds['B'] = None
        self.file_labels['B'].config(text="(none)", foreground='gray')
        self._net_cache = {}
        self._build_param_checkboxes()
        self._update_info()
        self._update_level_choices()
        self._on_plot_type_change()

    # ================= Port terminations =================
    def _term_adjustable(self):
        tags = self._loaded()
        return bool(tags) and all(self.ds[t].param_type == 'S' and
                                  not self.ds[t].mixed_mode_order for t in tags)

    def _file_refs(self):
        ts = self.ds['A']
        return [float(z) for z in ts.ref_impedances]

    def _terms_changed(self):
        return bool(self.term) and (
            not np.allclose(self.term, self._file_refs()) or
            any(c > 0 for c in self.term_c))

    def _port_term_text(self, i):
        text = f"{self.term[i]:g} Ω"
        if self.term_c[i] > 0:
            text += f" ∥ {self.term_c[i] * 1e12:g} pF"
        return text

    def _terms_text(self):
        texts = [self._port_term_text(i) for i in range(len(self.term))]
        if len(set(texts)) == 1:
            return texts[0]
        return ", ".join(f"P{i + 1}: {t}" for i, t in enumerate(texts))

    def _refresh_term_widgets(self):
        if not self.term:
            return
        sel = self.term_port.get()
        if sel == 'All':
            r_text = f"{self.term[0]:g}" if len(set(self.term)) == 1 else ''
            c_text = f"{self.term_c[0] * 1e12:g}" if len(set(self.term_c)) == 1 else ''
        else:
            i = int(sel) - 1
            r_text = f"{self.term[i]:g}"
            c_text = f"{self.term_c[i] * 1e12:g}"
        self.term_value.set(r_text)
        self.term_c_value.set(c_text)

        adjustable = self._term_adjustable()
        for w in self.term_widgets:
            if w is self.term_combo:
                w.state(['!disabled', 'readonly'] if adjustable else ['disabled'])
            else:
                w.state(['!disabled'] if adjustable else ['disabled'])

        if not adjustable:
            self.term_label.config(text="Fixed at file reference (mixed-mode or "
                                        "non-S-parameter data)")
        else:
            suffix = "" if self._terms_changed() else "  (file A values)"
            self.term_label.config(text=f"Terminations: {self._terms_text()}{suffix}")

    def _set_term(self, r=None, c=None):
        """Apply R (ohms) and/or C (farads) to the selected port (or all ports)"""
        sel = self.term_port.get()
        new_r, new_c = list(self.term), list(self.term_c)
        ports = range(len(new_r)) if sel == 'All' else [int(sel) - 1]
        for i in ports:
            if r is not None:
                new_r[i] = float(f"{r:.6g}")
            if c is not None:
                new_c[i] = float(f"{c:.6g}")
        if np.allclose(new_r, self.term) and \
                np.allclose(new_c, self.term_c, rtol=1e-9, atol=1e-18):
            self._refresh_term_widgets()
            return
        self.term, self.term_c = new_r, new_c
        self._refresh_term_widgets()
        self.plot_data()

    def _apply_term_entry(self, event=None):
        if not self._term_adjustable():
            return
        r_text = self.term_value.get().strip()
        c_text = self.term_c_value.get().strip()
        r = c = None
        try:
            if r_text:
                r = float(r_text)
                if r <= 0:
                    raise ValueError
            if c_text:
                c = float(c_text) * 1e-12
                if c < 0:
                    raise ValueError
        except ValueError:
            self.root.bell()
            self._refresh_term_widgets()
            return
        if r is None and c is None:
            self._refresh_term_widgets()
            return
        self._set_term(r, c)

    def _reset_term(self):
        if self.ds['A'] is None:
            return
        self.term = self._file_refs()
        self.term_c = [0.0] * len(self.term)
        self._refresh_term_widgets()
        self.plot_data()

    @staticmethod
    def _term_step(value, up, fine, vmin=0.1):
        """Step a value by ~5% (or ~1% fine), snapped to a round number"""
        step = nice_ceil(value * (0.01 if fine else 0.05))
        base = np.round(value / step) * step
        if up:
            new = base if base > value * (1 + 1e-9) else base + step
        else:
            new = base if base < value * (1 - 1e-9) else base - step
        return min(max(new, vmin), 1e6)

    def _cap_step(self, c_pf, up, fine, r):
        """
        Step a capacitance in pF. From zero, the first step is a round value
        whose reactance is about 10x R at the top frequency; stepping below
        that returns to zero.
        """
        fmax = max(self.ds[t].freq.max() for t in self._loaded()) or 1e9
        c0 = nice_ceil(1e12 / (2 * np.pi * fmax * 10 * r))
        if c_pf <= 0:
            return c0 if up else 0.0
        if not up and c_pf <= c0 * (1 + 1e-9):
            return 0.0
        return self._term_step(c_pf, up, fine, vmin=c0)

    def _terms_for(self, ts):
        """Termination R and C lists sized for this file's port count"""
        n = ts.num_ports
        refs = [float(z) for z in ts.ref_impedances]
        r = [self.term[i] if i < len(self.term) else refs[i] for i in range(n)]
        c = [self.term_c[i] if i < len(self.term_c) else 0.0 for i in range(n)]
        return r, c

    def _net_data(self, tag):
        """Network data for one file, with the current port terminations"""
        ts = self.ds[tag]
        if not self._term_adjustable() or not self._terms_changed():
            return ts.data

        r, c = self._terms_for(ts)
        key = (id(ts), tuple(r), tuple(c))
        if key in self._net_cache:
            return self._net_cache[key]

        grid = ts.param_grid
        n = len(grid)
        S = np.stack([np.stack([ts.data[grid[i][j]] for j in range(n)], axis=-1)
                      for i in range(n)], axis=-2)         # shape (points, n, n)
        refs = [float(z) for z in ts.ref_impedances]
        try:
            if not np.allclose(r, refs):
                S = renormalize(S, refs, r)
            if any(v > 0 for v in c):
                S = embed_shunt_c(S, ts.freq, r, c)
        except np.linalg.LinAlgError:
            return ts.data
        data = {grid[i][j]: S[:, i, j] for i in range(n) for j in range(n)}
        self._net_cache[key] = data
        return data

    def _traces(self, selected):
        """[(label, tag, param, freq, complex values), ...] for the selection"""
        out = []
        tags = self._loaded()
        both = len(tags) > 1
        for p in selected:
            for tag in tags:
                data = self._net_data(tag)
                if p not in data:
                    continue
                label = f'{p} [{tag}]' if both else p
                out.append((label, tag, p, self.ds[tag].freq, data[p]))
        return out

    def _trace_color(self, param):
        return self.trace_colors.get(param, TRACE_COLOR_CYCLE[0])

    # ================= Markers =================
    def _marker_hint(self):
        _, unit = freq_scale(max((self.ds[t].freq.max() for t in self._loaded()),
                                 default=1e9))
        self.marker_msg.set(f"A frequency ({unit}, or 145M, 2.4G) or a level "
                            f"such as S21=-3, S11=-20:2")
        self.marker_msg_label.config(fg='#7b8794')

    def _marker_message(self, text, error=False):
        self.marker_msg.set(text)
        self.marker_msg_label.config(fg='#b00020' if error else '#1a7f37')

    def _update_level_choices(self):
        """Trace names available to the level-marker helper"""
        labels = [t[0] for t in self._traces(list(self.param_vars))]
        self.level_combo['values'] = labels
        if labels and self.level_trace.get() not in labels:
            self.level_trace.set(labels[min(1, len(labels) - 1)])
        self._marker_hint()

    def clear_markers(self):
        for var in self.marker_text:
            var.set('')
        self._marker_hint()
        self.plot_data()

    def _trace_quantity(self, s, freq, qty):
        """Sampled trace in the level quantity: dB magnitude or degrees"""
        if qty == 'deg':
            return np.angle(s, deg=True), True
        return 20 * np.log10(np.maximum(np.abs(s), 1e-15)), False

    def _find_trace(self, param, tag):
        """(label, tag, param, freq, values) for a level spec, or None"""
        for entry in self._traces(list(self.param_vars)):
            if entry[2].upper() != param:
                continue
            if tag is None or entry[1] == tag:
                return entry
        return None

    def _resolve_markers(self):
        """
        One item per filled slot: dict with label, color, desc, f (Hz or None)
        and note.  Raises MarkerError, naming the slot, for a bad entry.

        A level marker also carries 'ref': the trace and quantity that placed
        it, so the readout table can show that value even when the trace is
        not among the plotted parameters.
        """
        scale, unit = freq_scale(max((self.ds[t].freq.max()
                                      for t in self._loaded()), default=1e9))
        items, cache = [], {}
        for k, var in enumerate(self.marker_text):
            text = var.get().strip()
            if not text:
                continue
            label = f'M{k + 1}'
            try:
                spec = parse_marker_spec(text, scale)
            except MarkerError as exc:
                raise MarkerError(f'Marker {label}: {exc}.') from None
            item = {'label': label, 'colour': MARKER_COLORS[k], 'note': '',
                    'k': k, 'ref': None}

            if spec['kind'] == 'freq':
                item.update(f=spec['f'], desc=f"{spec['f'] / scale:.6g} {unit}")
                items.append(item)
                continue

            entry = self._find_trace(spec['param'], spec['tag'])
            if entry is None:
                raise MarkerError(f"Marker {label}: no trace named {spec['param']}"
                                  f"{' [' + spec['tag'] + ']' if spec['tag'] else ''}.")
            _, _, _, freq, s = entry
            key = (entry[0], spec['qty'], spec['level'])
            if key not in cache:
                y, wrapped = self._trace_quantity(s, freq, spec['qty'])
                cache[key] = level_crossings(freq, y, spec['level'], wrapped)
            hits = cache[key]
            n = spec['n'] or 1
            unit_txt = 'dB' if spec['qty'] == 'dB' else '°'
            desc = f"{entry[0]} = {spec['level']:g} {unit_txt}"
            if spec['n'] or len(hits) > 1:
                desc += f" #{n}"
            item['desc'] = desc
            item['ref'] = {'label': entry[0], 'qty': spec['qty'],
                           'freq': freq, 's': s}
            if n <= len(hits):
                item['f'] = hits[n - 1]
            else:
                item['f'] = None
                item['note'] = ('not reached in the sweep' if not hits else
                                f"only {len(hits)} crossing"
                                f"{'s' if len(hits) > 1 else ''}")
            items.append(item)
        return items

    @staticmethod
    def _ref_columns(items, plotted_labels):
        """
        Extra readout columns for level markers whose defining trace is not
        plotted, so the level that placed the marker stays visible.  Returns
        [(heading, ref), ...], one per distinct trace and quantity.
        """
        out, seen = [], set()
        for it in items:
            ref = it.get('ref')
            if not ref or ref['label'] in plotted_labels:
                continue
            key = (ref['label'], ref['qty'])
            if key in seen:
                continue
            seen.add(key)
            unit = 'dB' if ref['qty'] == 'dB' else 'deg'
            out.append((f"{ref['label']} ({unit})", ref))
        return out

    def _ref_value(self, ref, f):
        """One defining-trace value at a marker frequency, as table text"""
        y, wrapped = self._trace_quantity(ref['s'], ref['freq'], ref['qty'])
        v = interp_trace(ref['freq'], y, f, wrapped)
        if not np.isfinite(v):
            return ''
        return f'{v:.3f} dB' if ref['qty'] == 'dB' else f'{v:.2f}°'

    def add_level_markers(self):
        """Put a marker on every crossing of the chosen level, in the free slots"""
        label = self.level_trace.get()
        if not self._loaded() or not label:
            self._marker_message("Load a file and select a trace first.", error=True)
            return
        try:
            level = float(self.level_value.get().replace(',', '.'))
        except ValueError:
            self._marker_message("The level must be a number.", error=True)
            return

        entry = next((e for e in self._traces(list(self.param_vars))
                      if e[0] == label), None)
        if entry is None:
            self._marker_message(f"{label} is not available.", error=True)
            return
        qty = self.level_qty.get()
        y, wrapped = self._trace_quantity(entry[4], entry[3], qty)
        hits = level_crossings(entry[3], y, level, wrapped)
        unit_txt = 'dB' if qty == 'dB' else '°'
        if not hits:
            self._marker_message(f"{label} does not cross {level:g} {unit_txt} "
                                 f"in this file.", error=True)
            return

        free = [k for k, v in enumerate(self.marker_text) if not v.get().strip()]
        if not free:
            self._marker_message("All six markers are in use; clear one first.",
                                 error=True)
            return

        param, tag = entry[2], entry[1]
        suffix = f'[{tag}]' if len(self._loaded()) > 1 else ''
        qty_txt = '' if qty == 'dB' else ' deg'
        added = []
        for n, k in enumerate(free[:len(hits)], 1):
            spec = f"{param}{suffix}{qty_txt}={level:g}"
            if len(hits) > 1:
                spec += f":{n}"
            self.marker_text[k].set(spec)
            added.append(f'M{k + 1}')
        times = {1: 'once', 2: 'twice'}.get(len(hits), f'{len(hits)} times')
        msg = f"Added {', '.join(added)}: {label} crosses {level:g} {unit_txt} {times}"
        if len(hits) > len(added):
            msg += f"; no free slot for the other {len(hits) - len(added)}"
        # Point out when the marker's own trace is not on screen
        var = self.param_vars.get(param)
        if var is not None and not var.get():
            msg += f"; {param} is not plotted, see its column in the table below"
        self.plot_data()
        self._marker_message(msg + '.')

    def _update_marker_table(self, columns, rows):
        """
        Show the marker readout table.  The table lives in a frame that was
        packed before the canvas, so it keeps its height; it is emptied and
        its children unpacked when there is nothing to show.
        """
        tree = self.marker_tree
        tree.delete(*tree.get_children())
        if not rows:
            tree.pack_forget()
            self.marker_hsb.pack_forget()
            return

        col_ids = [f'c{i}' for i in range(len(columns))]
        tree['columns'] = col_ids
        for i, (cid, head) in enumerate(zip(col_ids, columns)):
            tree.heading(cid, text=head)
            width = 70 if i == 0 else (150 if i == 1 else 110)
            tree.column(cid, width=width, anchor=tk.CENTER, stretch=False)
        for row in rows:
            tree.insert('', tk.END, values=row)
        tree.configure(height=min(len(rows), MAX_MARKERS))
        tree.pack(side=tk.TOP, fill=tk.X, padx=4)
        self.marker_hsb.pack(side=tk.TOP, fill=tk.X, padx=4)

    def _stagger(self, ax, xs):
        """Row index for each label so neighbouring labels don't overlap"""
        placed, rows = [], []
        for x in xs:
            try:
                xf = ax.transAxes.inverted().transform(
                    ax.transData.transform((x, 0)))[0]
            except Exception:
                xf = 0.0
            r = 0
            while any(rr == r and abs(xf - x0) < 0.05 for x0, rr in placed):
                r += 1
            placed.append((xf, r))
            rows.append(r)
        return rows

    # ================= Mouse wheel =================
    def _on_wheel(self, event):
        """
        Smith chart:  wheel = termination R or C (Shift = fine)
        Cartesian:    wheel = scale/div, Shift+wheel = shift one division,
                      Ctrl+wheel = termination R or C (Ctrl+Shift = fine)
        """
        if str(event.widget) != str(self.canvas.get_tk_widget()):
            return
        if not self._loaded():
            return
        view = self.plot_type.get()
        if view == 'table':
            return

        up = event.num == 4 or getattr(event, 'delta', 0) > 0
        shift = bool(event.state & 0x0001)
        ctrl = bool(event.state & 0x0004)

        if ctrl or view == 'smith':
            if self._term_adjustable():
                sel = self.term_port.get()
                i = 0 if sel == 'All' else int(sel) - 1
                if self.wheel_target.get() == 'C':
                    c_pf = self._cap_step(self.term_c[i] * 1e12, up, shift, self.term[i])
                    self._set_term(c=c_pf * 1e-12)
                else:
                    self._set_term(r=self._term_step(self.term[i], up, shift))
            return 'break'

        ys = self.yscale.get(self._yscale_key())
        if not ys or ys['div'] is None:
            return 'break'
        ys['auto'] = False
        if shift:
            ys['center'] += ys['div'] if up else -ys['div']
        else:
            new_div = step_125(ys['div'], larger=not up)   # wheel up = zoom in
            ys['div'] = min(max(new_div, 1e-6), 1e6)
        self.plot_data()
        return 'break'

    # ================= Table view =================
    @staticmethod
    def _resample(values, src_freq, dst_freq):
        """Interpolate onto another frequency grid; NaN outside the source span"""
        if len(src_freq) == len(dst_freq) and np.allclose(src_freq, dst_freq):
            return values
        inside = (dst_freq >= src_freq[0]) & (dst_freq <= src_freq[-1])
        if np.iscomplexobj(values):
            out = np.interp(dst_freq, src_freq, values.real).astype(complex)
            out += 1j * np.interp(dst_freq, src_freq, values.imag)
        else:
            out = np.interp(dst_freq, src_freq, values).astype(float)
        out = np.where(inside, out, np.nan)
        return out

    def _grids_differ(self):
        tags = self._loaded()
        if len(tags) < 2:
            return False
        fa, fb = self.ds['A'].freq, self.ds['B'].freq
        return len(fa) != len(fb) or not np.allclose(fa, fb)

    def _table_data(self, selected):
        """Return (headings, 2-D array of values, display formats)"""
        tags = self._loaded()
        both = len(tags) > 1
        ref_freq = self.ds[tags[0]].freq               # file A's grid
        scale, unit = freq_scale(ref_freq.max())
        fmt = self.table_format.get()

        headings = [f'Freq ({unit})']
        columns = [ref_freq / scale]
        formats = ['{:.6g}']

        # Values (and group delay) for each file, aligned to the reference grid
        include_gd = self.table_gd.get()
        aligned, delays = {}, {}
        if include_gd:
            aperture = self._aperture()
        for p in selected:
            for tag in tags:
                data = self._net_data(tag)
                if p not in data:
                    continue
                f = self.ds[tag].freq
                aligned[(p, tag)] = self._resample(data[p], f, ref_freq)
                if include_gd:
                    tau = self._group_delay(data[p], f, aperture)
                    delays[(p, tag)] = self._resample(tau, f, ref_freq)

        if include_gd and delays:
            allt = np.concatenate(list(delays.values()))
            finite = np.abs(allt[np.isfinite(allt)])
            tscale, tunit = time_scale(finite.max() if finite.size and
                                       finite.max() > 0 else 1e-9)

        def add(heading, values, form):
            headings.append(heading)
            columns.append(values)
            formats.append(form)

        for p in selected:
            present = [t for t in tags if (p, t) in aligned]
            for tag in present:
                s = aligned[(p, tag)]
                sfx = f' [{tag}]' if both else ''
                angle = np.angle(s, deg=True)
                if fmt == 'db':
                    add(f'{p}{sfx} (dB)',
                        20 * np.log10(np.maximum(np.abs(s), 1e-15)), '{:.3f}')
                    add(f'{p}{sfx} (deg)', angle, '{:.2f}')
                elif fmt == 'ma':
                    add(f'|{p}|{sfx}', np.abs(s), '{:.5f}')
                    add(f'{p}{sfx} (deg)', angle, '{:.2f}')
                else:
                    add(f'Re({p}){sfx}', s.real, '{:.5f}')
                    add(f'Im({p}){sfx}', s.imag, '{:.5f}')
                if include_gd and (p, tag) in delays:
                    add(f'{p}{sfx} GD ({tunit})', delays[(p, tag)] / tscale, '{:.4f}')

            # Optional A - B difference columns
            if self.table_delta.get() and len(present) == 2:
                sa, sb = aligned[(p, 'A')], aligned[(p, 'B')]
                if fmt == 'db':
                    da = 20 * np.log10(np.maximum(np.abs(sa), 1e-15))
                    db_ = 20 * np.log10(np.maximum(np.abs(sb), 1e-15))
                    add(f'Δ{p} (dB)', da - db_, '{:.3f}')
                    diff = np.angle(sa, deg=True) - np.angle(sb, deg=True)
                    add(f'Δ{p} (deg)', (diff + 180) % 360 - 180, '{:.2f}')
                elif fmt == 'ma':
                    add(f'Δ|{p}|', np.abs(sa) - np.abs(sb), '{:.5f}')
                    diff = np.angle(sa, deg=True) - np.angle(sb, deg=True)
                    add(f'Δ{p} (deg)', (diff + 180) % 360 - 180, '{:.2f}')
                else:
                    add(f'ΔRe({p})', sa.real - sb.real, '{:.5f}')
                    add(f'ΔIm({p})', sa.imag - sb.imag, '{:.5f}')
                add(f'|Δ{p}|', np.abs(sa - sb), '{:.5f}')
                if include_gd and (p, 'A') in delays and (p, 'B') in delays:
                    add(f'Δ{p} GD ({tunit})',
                        (delays[(p, 'A')] - delays[(p, 'B')]) / tscale, '{:.4f}')

        return headings, np.column_stack(columns), formats

    def _update_table(self):
        self.tree.delete(*self.tree.get_children())

        if not self._loaded():
            self.tree['columns'] = ()
            self.table_status.config(text="Load a Touchstone file to begin")
            return

        selected = self._selected_params()
        if not selected:
            self.tree['columns'] = ()
            self.table_status.config(text="Select at least one parameter")
            return

        headings, table, formats = self._table_data(selected)
        col_ids = [f'c{i}' for i in range(len(headings))]
        self.tree['columns'] = col_ids
        for i, (cid, heading) in enumerate(zip(col_ids, headings)):
            self.tree.heading(cid, text=heading)
            self.tree.column(cid, width=115 if i == 0 else 100,
                             anchor=tk.E, stretch=False)

        for k, row in enumerate(table):
            values = ['' if not np.isfinite(v) else f.format(v)
                      for f, v in zip(formats, row)]
            self.tree.insert('', tk.END, values=values,
                             tags=('odd',) if k % 2 else ())

        tags = self._loaded()
        status = (f"{len(table)} frequency points × {len(selected)} "
                  f"parameter(s)  —  file(s) {', '.join(tags)}")
        if self._grids_differ():
            status += "  —  B interpolated onto A's frequencies"
        if self.table_gd.get():
            status += f"  —  GD aperture ±{self._aperture()} pts"
        if self._terms_changed():
            status += f"  —  terminations {self._terms_text()}"
        self.table_status.config(text=status)

    def export_csv(self):
        if not self._loaded():
            messagebox.showinfo("Export CSV", "Load a Touchstone file first.")
            return
        selected = self._selected_params()
        if not selected:
            messagebox.showinfo("Export CSV", "Select at least one parameter.")
            return

        base = os.path.splitext(os.path.basename(self._primary().filename))[0]
        if self.ds['B'] is not None:
            base += '_compare'
        filename = filedialog.asksaveasfilename(
            title="Export Table", defaultextension=".csv",
            initialfile=f"{base}.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not filename:
            return

        headings, table, _ = self._table_data(selected)
        try:
            with open(filename, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                for tag in self._loaded():
                    writer.writerow([f'# File {tag}', self.ds[tag].filename])
                writer.writerow(headings)
                for row in table:
                    writer.writerow(['' if not np.isfinite(v) else f'{v:.10g}'
                                     for v in row])
        except OSError as e:
            messagebox.showerror("Export CSV", f"Could not save file:\n{e}")
            return

        messagebox.showinfo("Export CSV", f"Saved {len(table)} rows to\n{filename}")

    # ================= Plotting =================
    def _show_message(self, ax, text):
        ax.text(0.5, 0.5, text, ha='center', va='center',
                transform=ax.transAxes, wrap=True)
        ax.axis('off')
        self._update_marker_table([], [])
        self.canvas.draw()

    def plot_data(self):
        view = self.plot_type.get()
        self._show_view(view)

        if view == 'table':
            self._update_table()
            return

        self.fig.clear()
        ax = self.fig.add_subplot(111)
        self._smith_ax = self._cart_ax = None

        if not self._loaded():
            self._show_message(ax, 'Load a Touchstone file to begin')
            return

        selected = self._selected_params()
        if not selected:
            self._show_message(ax, 'Select at least one parameter')
            return

        if view == 'smith':
            types = {self.ds[t].param_type for t in self._loaded()}
            if types != {'S'}:
                self._show_message(
                    ax, 'The Smith chart requires S-parameters.\n'
                        f'Loaded file(s) hold {", ".join(sorted(types))}-parameters;\n'
                        'use the Cartesian or Data Table view.')
                return
            self._plot_smith(ax, selected)
        else:
            self._plot_cartesian(ax, selected)

        self.fig.tight_layout()
        self.canvas.draw()

    def _on_home(self):
        """Toolbar Home: restore the default view for the current plot"""
        if self.plot_type.get() == 'cartesian':
            ys = self.yscale.get(self._yscale_key())
            if ys:
                ys['auto'] = True
        self.plot_data()
        self.toolbar.update()          # clear the toolbar's zoom/pan history

    def _file_legend(self):
        """Legend entries identifying the line style of each file"""
        handles, labels = [], []
        if len(self._loaded()) > 1:
            for tag in self._loaded():
                handles.append(Line2D([], [], color='k', linewidth=1.2,
                                      linestyle=TAG_STYLE[tag]))
                labels.append(f'[{tag}] {os.path.basename(self.ds[tag].filename)}')
        return handles, labels

    # ---------------- Smith chart overlays ----------------
    def _overlay_list(self, var, entry, minimum):
        """Validated value list for an overlay entry (red text when invalid)"""
        values = parse_value_list(var.get(), minimum)
        entry.configure(foreground='red' if values is None else 'black')
        return values or []

    def _draw_overlays(self, ax):
        """Constant-Q arcs and constant-VSWR circles"""
        if self.show_q.get():
            for q in self._overlay_list(self.q_values, self.q_entry, 0.0):
                for upper in (True, False):
                    g = q_arc(q, upper)
                    ax.plot(g.real, g.imag, color=Q_COLOR, lw=1.0, ls=(0, (5, 3)),
                            alpha=0.85, zorder=3)
                    apex = g[len(g) // 2]
                    ax.annotate(f'Q={q:g}', (apex.real, apex.imag),
                                xytext=(3, 3 if upper else -3),
                                textcoords='offset points', ha='left',
                                va='bottom' if upper else 'top', fontsize=7.5,
                                color=Q_COLOR, zorder=3,
                                bbox=dict(boxstyle='round,pad=0.1', fc='white',
                                          ec='none', alpha=0.7))

        if self.show_vswr.get():
            for s in self._overlay_list(self.vswr_values, self.vswr_entry, 1.0):
                g = vswr_circle(s)
                ax.plot(g.real, g.imag, color=VSWR_COLOR, lw=1.1, ls='-.',
                        alpha=0.9, zorder=3)
                top = g[int(np.argmax(g.imag))]
                ax.annotate(f'VSWR {s:g}', (top.real, top.imag), xytext=(0, 2),
                            textcoords='offset points', ha='center', va='bottom',
                            fontsize=7.5, color=VSWR_COLOR, zorder=3,
                            bbox=dict(boxstyle='round,pad=0.1', fc='white',
                                      ec='none', alpha=0.7))

    # ---------------- Smith chart ----------------
    @staticmethod
    def _fmt_complex(z, digits=2):
        sign = '+' if z.imag >= 0 else '−'
        return f'{z.real:.{digits}f} {sign} j{abs(z.imag):.{digits}f}'

    def _impedance_text(self, gamma, z0):
        """'Z = R + jX Ohm  [Y = ...]  Gamma = ...  VSWR = ...  Q = ...'"""
        mag = abs(gamma)
        g_text = f'Γ = {mag:.3f}∠{np.degrees(np.angle(gamma)):.1f}°'
        s_text = '∞' if mag >= 1 - 1e-12 else f'{(1 + mag) / (1 - mag):.3f}'
        tail = f'{g_text}   VSWR = {s_text}'

        if abs(1 - gamma) < 1e-9:
            return f'Z = ∞ (open)    {tail}'
        z = z0 * (1 + gamma) / (1 - gamma)
        text = f'Z = {self._fmt_complex(z)} Ω'
        if self.smith_mode.get() in ('Y', 'ZY'):
            if abs(z) < 1e-12:
                text += '    Y = ∞ (short)'
            else:
                text += f'    Y = {self._fmt_complex(1e3 / z, 3)} mS'
        q_text = f'Q = {abs(z.imag) / z.real:.3g}' if z.real > 1e-12 else 'Q = ∞'
        return f'{text}    {tail}   {q_text}'

    def _nearest_smith_point(self, x, y, max_px=12):
        """Nearest plotted data point within max_px pixels of the cursor"""
        traces = getattr(self, '_smith_traces', None)
        ax = getattr(self, '_smith_ax', None)
        if not traces or ax is None:
            return None
        cursor = ax.transData.transform((x, y))
        best = None
        for label, tag, param, freq, s in traces:
            pts = ax.transData.transform(np.column_stack([s.real, s.imag]))
            d = np.hypot(pts[:, 0] - cursor[0], pts[:, 1] - cursor[1])
            i = int(np.argmin(d))
            if d[i] <= max_px and (best is None or d[i] < best[0]):
                best = (d[i], label, param, freq[i], s[i])
        if best is None:
            return None
        return best[1], best[2], best[3], best[4]

    def _smith_readout(self, x, y):
        """
        Cursor readout. Always shows the impedance (R + jX); near a data point
        it also identifies the trace and frequency.
        """
        gamma = complex(x, y)
        parts = []
        if abs(gamma) <= 1.0005:
            parts.append(self._impedance_text(gamma, self._readout_z0))

        snap = self._nearest_smith_point(x, y)
        if snap:
            label, param, f, value = snap
            scale, unit = freq_scale(max(self.ds[t].freq.max()
                                         for t in self._loaded()))
            head = f'{label} @ {f / scale:.6g} {unit}:   '
            r, c = self.param_pos[param]
            if r == c:
                z0 = self.term[r] if r < len(self.term) else self._readout_z0
                parts = [head + self._impedance_text(value, z0)]
            else:
                mag = abs(value)
                db = 20 * np.log10(max(mag, 1e-15))
                parts.append(f'{head}|{param}| = {mag:.3f} ({db:.2f} dB)  '
                             f'∠{np.degrees(np.angle(value)):.1f}°')
        return '     |     '.join(parts)

    @staticmethod
    def _endpoint_label(kind, values_by_tag, scale, unit):
        """
        'Start 0.8 GHz' when every trace starts at the same frequency, else
        'Start  A 0.8, B 1 GHz' naming each file.
        """
        if not values_by_tag:
            return kind
        values = list(values_by_tag.values())
        if len(set(f'{v / scale:.6g}' for v in values)) == 1:
            return f'{kind} {values[0] / scale:.6g} {unit}'
        parts = ', '.join(f'{tag} {v / scale:.6g}'
                          for tag, v in values_by_tag.items())
        return f'{kind}  {parts} {unit}'

    def _plot_smith(self, ax, selected):
        mode = self.smith_mode.get()
        draw_smith_grid(ax, mode, self.grid_colors)
        self._draw_overlays(ax)

        traces = self._traces(selected)
        for label, tag, param, freq, s in traces:
            color = self._trace_color(param)
            ax.plot(s.real, s.imag, TAG_STYLE[tag], color=color, marker='.',
                    markersize=3, linewidth=1.5, label=label, zorder=4)
            ax.plot(s.real[0], s.imag[0], 'o', color=color,
                    markerfacecolor='white', markersize=8, zorder=6)
            ax.plot(s.real[-1], s.imag[-1], 's', color=color,
                    markersize=7, zorder=6)

        # Start / End legend entries carry the sweep's end frequencies
        scale, funit = freq_scale(max(self.ds[t].freq.max()
                                      for t in self._loaded()))
        shown = []
        for _, tag, _, _, _ in traces:
            if tag not in shown:
                shown.append(tag)
        starts = {t: self.ds[t].freq[0] for t in shown}
        stops = {t: self.ds[t].freq[-1] for t in shown}

        handles, labels = ax.get_legend_handles_labels()
        handles += [Line2D([], [], marker='o', color='k', linestyle='',
                           markerfacecolor='white'),
                    Line2D([], [], marker='s', color='k', linestyle='')]
        labels += [self._endpoint_label('Start', starts, scale, funit),
                   self._endpoint_label('End', stops, scale, funit)]
        if mode == 'ZY':
            handles += [Line2D([], [], color=self.grid_colors['Z'], linewidth=1),
                        Line2D([], [], color=self.grid_colors['Y'], linewidth=1)]
            labels += ['Z grid', 'Y grid']
        fh, fl = self._file_legend()
        handles += fh
        labels += fl
        ax.legend(handles, labels, loc='upper right', fontsize=8)

        # Normalized to the termination of the port of the first selected
        # reflection parameter, or port 1
        port = 0
        for p in selected:
            r, c = self.param_pos[p]
            if r == c:
                port = r
                break
        self._readout_z0 = self.term[port] if port < len(self.term) else 50.0
        z0_text = f'Z0 = {self._readout_z0:g} Ω'
        if len(set(self.term)) > 1:
            z0_text += f' (port {port + 1})'

        title = {'Z': 'Impedance', 'Y': 'Admittance', 'ZY': 'Immittance'}[mode]
        ax.set_title(f'Smith Chart ({title}, {z0_text})', fontsize=12)
        self._smith_traces = traces
        self._smith_ax = ax
        ax.format_coord = lambda x, y: ''

        self._markers_smith(ax, traces)

    def _markers_smith(self, ax, traces):
        """
        Marker rings on each trace, plus the readout table.

        On the Smith chart the curve between two samples IS the straight line
        between the two complex values, so interpolating the complex value
        matches what is drawn.
        """
        try:
            items = self._resolve_markers()
        except MarkerError as exc:
            self._marker_message(str(exc), error=True)
            self._update_marker_table([], [])
            return
        if not items:
            self._update_marker_table([], [])
            return

        scale, unit = freq_scale(max(self.ds[t].freq.max() for t in self._loaded()))
        plotted = [t[0] for t in traces]
        refs = self._ref_columns(items, plotted)
        columns = ['Marker', 'Set by', f'Freq ({unit})'] + plotted + \
                  [h for h, _ in refs]
        rows = []
        for it in items:
            f = it['f']
            if f is None:
                rows.append([it['label'], it['desc'], it['note']] +
                            [''] * (len(traces) + len(refs)))
                continue
            values, labelled = [], False
            for label, tag, param, freq, s in traces:
                g = interp_complex(s, freq, f)
                if not np.isfinite(g.real):
                    values.append('')
                    continue
                r, c = self.param_pos[param]
                if r == c:
                    z0 = self.term[r] if r < len(self.term) else self._readout_z0
                    if abs(1 - g) < 1e-9:
                        values.append('∞')
                    else:
                        z = z0 * (1 + g) / (1 - g)
                        values.append(f'{self._fmt_complex(z)} Ω')
                else:
                    values.append(f'{abs(g):.3f}∠'
                                  f'{np.degrees(np.angle(g)):.1f}°')
                ax.plot(g.real, g.imag, 'o', ms=7, mfc='white',
                        mec=it['colour'], mew=1.8, zorder=8)
                if not labelled:
                    ax.annotate(it['label'], (g.real, g.imag), xytext=(5, 4),
                                textcoords='offset points', fontsize=8,
                                fontweight='bold', color=it['colour'], zorder=9)
                    labelled = True
            rows.append([it['label'], it['desc'], f'{f / scale:.6g}'] + values +
                        [self._ref_value(ref, f) for _, ref in refs])
        self._update_marker_table(columns, rows)

    # ---------------- Cartesian ----------------
    def _plot_cartesian(self, ax, selected):
        qty = self.cart_quantity.get()
        use_db = self.mag_scale.get() == 'db'
        unwrap = self.unwrap_phase.get()
        traces = self._traces(selected)

        fmax = max(self.ds[t].freq.max() for t in self._loaded())
        scale, unit = freq_scale(fmax)

        if qty == 'gd':
            aperture = self._aperture()
            delays = {label: self._group_delay(s, freq, aperture)
                      for label, tag, param, freq, s in traces}
            allt = np.concatenate(list(delays.values())) if delays else np.array([])
            finite = np.abs(allt[np.isfinite(allt)])
            tscale, tunit = time_scale(finite.max() if finite.size and
                                       finite.max() > 0 else 1e-9)

        plotted, raw_by_label = [], {}
        for label, tag, param, freq, s in traces:
            f = freq / scale
            x = f
            if qty == 'mag':
                mag = np.abs(s)
                y = raw = 20 * np.log10(np.maximum(mag, 1e-15)) if use_db else mag
            elif qty == 'phase':
                if unwrap:
                    y = raw = np.rad2deg(np.unwrap(np.angle(s)))
                else:
                    raw = np.angle(s, deg=True)
                    x, y = self._break_wraps(f, raw)
            else:
                y = raw = delays[label] / tscale
            ax.plot(x, y, TAG_STYLE[tag], color=self._trace_color(param),
                    linewidth=1.5, label=label)
            plotted.append((label, f, raw))
            raw_by_label[label] = raw

        if self.log_freq.get():
            fmin = min(self.ds[t].freq.min() for t in self._loaded()) / scale
            if fmin > 0:
                ax.set_xscale('log')
                self._format_log_axis(ax, fmin, fmax / scale)

        if qty == 'mag':
            ax.set_ylabel('Magnitude (dB)' if use_db else 'Magnitude (linear)')
            title = 'Magnitude vs Frequency'
            y_unit = 'dB' if use_db else ''
        elif qty == 'phase':
            ax.set_ylabel('Phase (deg)')
            title = 'Phase vs Frequency' + (' (unwrapped)' if unwrap else '')
            y_unit = 'deg'
        else:
            ax.set_ylabel(f'Group Delay ({tunit})')
            title = f'Group Delay vs Frequency (aperture ±{aperture} pts)'
            y_unit = tunit

        if self._terms_changed():
            title += f'\nTerminations: {self._terms_text()}'
        ax.set_title(title, fontsize=12)

        self._apply_yscale(ax, self._yscale_key(), y_unit)

        ax.set_xlabel(f'Frequency ({unit})')
        ax.grid(True, which='both', color=self.cart_grid_color, alpha=0.4)
        handles, labels = ax.get_legend_handles_labels()
        fh, fl = self._file_legend()
        ax.legend(handles + fh, labels + fl, loc='best', fontsize=8)

        # Data for the readout line (formats match the data table)
        self._cart_ax = ax
        self._cart_traces = plotted
        self._cart_funit = unit
        if qty == 'mag':
            self._cart_vfmt, self._cart_vunit = \
                ('{:.3f}', ' dB') if use_db else ('{:.5f}', '')
        elif qty == 'phase':
            self._cart_vfmt, self._cart_vunit = '{:.2f}', '°'
        else:
            self._cart_vfmt, self._cart_vunit = '{:.4f}', f' {tunit}'
        ax.format_coord = lambda x, y: ''

        # Markers read the plotted quantity, interpolated between samples
        # exactly as the curve is drawn (see interp_trace).
        wrapped = qty == 'phase' and not unwrap

        def value_at(entry, fhz):
            label, tag, param, freq, s = entry
            return interp_trace(freq, raw_by_label[label], fhz, wrapped)

        self._markers_cartesian(ax, traces, value_at, scale, unit)

    def _markers_cartesian(self, ax, traces, value_at, scale, unit):
        """Marker lines, labels, dots on every trace, and the readout table"""
        try:
            items = self._resolve_markers()
        except MarkerError as exc:
            self._marker_message(str(exc), error=True)
            self._update_marker_table([], [])
            return
        if not items:
            self._update_marker_table([], [])
            return

        placed = [it for it in items if it['f'] is not None]
        rows_idx = self._stagger(ax, [it['f'] / scale for it in placed])
        lo, hi = ax.get_xlim()
        plotted = [t[0] for t in traces]
        refs = self._ref_columns(items, plotted)
        columns = ['Marker', 'Set by', f'Freq ({unit})'] + plotted + \
                  [h for h, _ in refs]
        rows = []
        k = 0
        for it in items:
            f = it['f']
            if f is None:
                rows.append([it['label'], it['desc'], it['note']] +
                            [''] * (len(traces) + len(refs)))
                continue
            xm = f / scale
            inside = lo <= xm <= hi
            if inside:
                ax.axvline(xm, color=it['colour'], ls=':', lw=1.2, zorder=1)
                ax.annotate(it['label'], (xm, 1.0), xycoords=('data', 'axes fraction'),
                            xytext=(0, 2 + 14 * rows_idx[k]),
                            textcoords='offset points', ha='center', va='bottom',
                            annotation_clip=False, fontsize=8, fontweight='bold',
                            color=it['colour'], zorder=7,
                            bbox=dict(boxstyle='round,pad=0.15', fc='white',
                                      ec=it['colour'], lw=0.8))
            values = []
            for entry in traces:
                v = value_at(entry, f)
                if v is None or not np.isfinite(v):
                    values.append('')
                    continue
                values.append(f'{self._cart_vfmt.format(v)}{self._cart_vunit}')
                if inside:
                    ax.plot(xm, v, 'o', ms=6, mfc='white', mec=it['colour'],
                            mew=1.6, zorder=8)
            rows.append([it['label'], it['desc'],
                         f'{xm:.6g}' + ('' if inside else ' *')] + values +
                        [self._ref_value(ref, f) for _, ref in refs])
            k += 1
        if rows_idx:
            ax.set_title(ax.get_title(), fontsize=12,
                         pad=8 + 14 * (1 + max(rows_idx)))
        self._update_marker_table(columns, rows)

    # ---------------- Readout line ----------------
    def _on_motion(self, event):
        """Update the readout line below the plot"""
        text = ''
        view = self.plot_type.get()
        if event.inaxes is not None and event.xdata is not None:
            try:
                if view == 'smith' and event.inaxes is getattr(self, '_smith_ax', None):
                    text = self._smith_readout(event.xdata, event.ydata)
                elif view == 'cartesian' and \
                        event.inaxes is getattr(self, '_cart_ax', None):
                    text = self._cart_readout(event.xdata, event.ydata)
            except Exception:
                text = ''
        self.readout_var.set(text)

    def _cart_readout(self, x, y):
        """
        Cartesian readout: cursor position, plus each trace's value at its own
        data point nearest the cursor (same precision as the data table).
        """
        ax = self._cart_ax
        cursor_px = ax.transData.transform((x, y))[0]
        fmt, vunit, funit = self._cart_vfmt, self._cart_vunit, self._cart_funit

        parts, shown_f = [], None
        for label, f, raw in self._cart_traces:
            px = ax.transData.transform(np.column_stack([f, np.zeros_like(f)]))[:, 0]
            i = int(np.argmin(np.abs(px - cursor_px)))
            if shown_f is None:
                shown_f = f[i]
            tail = '' if np.isclose(f[i], shown_f) else f' @ {f[i]:.6g}'
            parts.append(f'{label}{tail} = {fmt.format(raw[i])}{vunit}')

        head = f'Cursor: {x:.6g} {funit}, {y:.4g}{vunit}'
        if shown_f is None:
            return head
        return f'{head}     |     {shown_f:.6g} {funit}:   ' + '    '.join(parts)

    # ---------------- Vertical scale control ----------------
    def _yscale_key(self):
        """Each plotted quantity keeps its own scale settings"""
        qty = self.cart_quantity.get()
        if qty == 'mag':
            return 'mag_db' if self.mag_scale.get() == 'db' else 'mag_lin'
        if qty == 'phase':
            return 'phase_unwrap' if self.unwrap_phase.get() else 'phase_wrap'
        return 'gd'

    @staticmethod
    def _auto_yscale(ax, key):
        """Choose a 1-2-5 scale/div and center that fit all traces in 10 divisions"""
        if key == 'phase_wrap':
            return 45.0, 0.0
        arrays = [np.asarray(l.get_ydata(), dtype=float) for l in ax.get_lines()]
        y = np.concatenate(arrays) if arrays else np.array([])
        y = y[np.isfinite(y)]
        if y.size == 0:
            return 1.0, 0.0

        lo, hi = y.min(), y.max()
        span = hi - lo if hi > lo else (abs(hi) * 0.1 or 1.0)
        div = nice_ceil(span / 8)            # leaves a little margin
        while True:
            center = div * np.round((lo + hi) / 2 / div)
            if center - 5 * div <= lo and center + 5 * div >= hi:
                return div, center
            div = step_125(div, larger=True)

    def _apply_yscale(self, ax, key, unit):
        # Stored scales are discarded when the loaded files change
        owner = tuple(id(self.ds[t]) for t in TAGS)
        if self._yscale_owner != owner:
            self.yscale = {}
            self._yscale_owner = owner

        ys = self.yscale.setdefault(key, {'auto': True, 'div': None, 'center': None})
        if ys['auto']:
            ys['div'], ys['center'] = self._auto_yscale(ax, key)

        div, center = ys['div'], ys['center']
        bottom = center - 5 * div
        ax.set_ylim(bottom, center + 5 * div)
        ax.set_yticks(bottom + div * np.arange(11))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, pos: f'{v:.6g}'))

        self.ys_div.set(f'{div:g}')
        self.ys_center.set(f'{center:g}')
        self.ys_unit_label.config(text=unit)
        self.ys_center_unit.config(text=unit)

    def _on_ys_entry(self, event=None):
        ys = self.yscale.get(self._yscale_key())
        if not ys or ys['div'] is None:
            return
        try:
            div = float(self.ys_div.get())
            center = float(self.ys_center.get())
            if div <= 0:
                raise ValueError
        except ValueError:
            self.ys_div.set(f"{ys['div']:g}")
            self.ys_center.set(f"{ys['center']:g}")
            self.root.bell()
            return
        if np.isclose(div, ys['div']) and np.isclose(center, ys['center']):
            return
        ys.update(auto=False, div=div, center=center)
        self.plot_data()

    def _on_ys_auto(self):
        ys = self.yscale.get(self._yscale_key())
        if ys:
            ys['auto'] = True
            self.plot_data()

    # ---------------- Group delay & phase helpers ----------------
    def _aperture(self):
        """Read and sanitize the group delay aperture setting"""
        try:
            h = int(self.gd_aperture.get())
        except ValueError:
            h = 1
        h = max(1, min(h, 50))
        self.gd_aperture.set(str(h))
        return h

    def _group_delay(self, s, freq, h):
        """
        Group delay tau = -d(phase)/d(omega), computed as a difference
        between points i-h and i+h (clipped at the band edges).

        When a trace passes through (or very near) a null, its phase jumps by
        180 degrees between adjacent points. That jump is not phase slope; it
        would appear as a large spike in the delay. With "Remove null phase
        jumps" enabled, any step larger than 90 degrees that occurs where the
        magnitude is below 10% of the trace maximum has 180 degrees removed.
        """
        n = len(freq)
        if n < 2:
            return np.full(n, np.nan)

        step = np.diff(np.angle(s))
        step = (step + np.pi) % (2 * np.pi) - np.pi

        if self.gd_null_fix.get():
            mag = np.abs(s)
            near_null = np.minimum(mag[:-1], mag[1:]) < 0.1 * mag.max()
            jump = (np.abs(step) > np.pi / 2) & near_null
            step[jump] -= np.pi * np.sign(step[jump])

        phase = np.concatenate([[0.0], np.cumsum(step)])   # unwrapped phase
        idx = np.arange(n)
        i0 = np.clip(idx - h, 0, n - 1)
        i1 = np.clip(idx + h, 0, n - 1)
        with np.errstate(divide='ignore', invalid='ignore'):
            return -(phase[i1] - phase[i0]) / (2 * np.pi * (freq[i1] - freq[i0]))

    @staticmethod
    def _break_wraps(x, y_deg):
        """Insert NaN gaps at +/-180 deg wraps so no vertical lines are drawn"""
        jumps = np.where(np.abs(np.diff(y_deg)) > 180)[0] + 1
        return np.insert(x, jumps, np.nan), np.insert(y_deg, jumps, np.nan)

    @staticmethod
    def _format_log_axis(ax, fmin, fmax):
        """Plain-number tick labels on a log frequency axis"""
        plain = FuncFormatter(lambda v, pos: f'{v:g}')
        decades = np.log10(fmax / fmin)

        if decades < 1:
            ax.xaxis.set_major_locator(MaxNLocator(nbins=8))
            ax.xaxis.set_major_formatter(plain)
            ax.xaxis.set_minor_formatter(NullFormatter())
        else:
            ax.xaxis.set_major_locator(LogLocator(base=10))
            ax.xaxis.set_minor_locator(LogLocator(base=10, subs=np.arange(2, 10)))
            ax.xaxis.set_major_formatter(plain)

            def minor_label(v, pos):
                if decades > 3:
                    return ''
                mantissa = v / 10 ** np.floor(np.log10(v))
                return f'{v:g}' if round(mantissa) in (2, 5) and \
                    abs(mantissa - round(mantissa)) < 1e-6 else ''

            ax.xaxis.set_minor_formatter(FuncFormatter(minor_label))


if __name__ == "__main__":
    root = tk.Tk()
    app = TouchstoneGUI(root)
    root.mainloop()
