/*
 * ArtworkReport shared display engine (JavaScript).
 *
 * Loaded identically by the desktop Qt analysis windows (QWebEngineView)
 * and by the future self-contained interactive HTML export: one single
 * implementation of every display computation, so both hosts show
 * exactly the same curves for the same data and options.
 *
 * Responsibilities (display only -- data integrity stays on the Python
 * side in artworkreport.plots.payload):
 *   - unit conversions of the x axis (nm <-> cm^-1 <-> eV,
 *     Raman shift -> nm with the laser excitation, XRF keV <-> canal
 *     from the calibration table), y axis (absorbance <-> transmittance)
 *   - normalisation modes: total area, minimum subtraction, maximum = 1,
 *     minimum subtracted then maximum = 1 (map to [0, 1]), optionally
 *     restricted to bounds given in the displayed axis unit
 *   - the dual nm scale at the top when cm^-1 or eV is displayed
 *   - the visible-light "rainbow" band pinned to the top of the plot,
 *     regenerated on zoom (port of SpectreVIScm / wavelength_to_rgb,
 *     Dan Bruton's approximation, window 350-850 nm)
 *
 * Public API:
 *   ArtworkReportSpectra.render(container, payload, options)
 *   ArtworkReportSpectra.update(container, options)
 *
 * The host page must load plotly.js before this file (the plotly Python
 * package provides it offline via plotly.offline.get_plotlyjs()).
 */
(function (global) {
    "use strict";

    var CM1_PER_EV_NM = 1e7; // lambda (nm) * wavenumber (cm^-1) = 1e7
    var EV_NM = 1239.841984; // lambda (nm) * energy (eV) = 1239.84...

    // Visible band considered for the rainbow: UV 350 nm / IR 850 nm.
    var RAINBOW_UV_NM = 350;
    var RAINBOW_IR_NM = 850;
    var RAINBOW_SAMPLES = 160;

    var _state = new Map(); // container -> {payload, options}

    // ------------------------------------------------------------------
    // Wavelength -> RGB (Dan Bruton's approximation, port of
    // wavelength_to_rgb used by the reference matplotlib implementation).
    // Alpha ramps 350->380 nm and 750->850 nm, zero outside 350-850.
    // ------------------------------------------------------------------
    function wavelengthToRgb(wavelength, gamma) {
        gamma = gamma || 0.8;
        wavelength = Number(wavelength);
        var alpha;
        if (wavelength >= 400 && wavelength <= 750) {
            alpha = 1.0;
        } else if (wavelength > 750 && wavelength <= 850) {
            alpha = 0.01 * (850 - wavelength);
        } else if (wavelength < 400 && wavelength >= 350) {
            alpha = 0.02 * (wavelength - 350);
        } else {
            alpha = 0.0;
        }
        var w = Math.min(Math.max(wavelength, 380), 750);
        var r = 0, g = 0, b = 0, attenuation;
        if (w >= 380 && w < 440) {
            attenuation = 0.3 + 0.7 * (w - 380) / (440 - 380);
            r = Math.pow((-(w - 440) / (440 - 380)) * attenuation, gamma);
            g = 0.0;
            b = Math.pow(attenuation, gamma);
        } else if (w >= 440 && w < 490) {
            g = Math.pow((w - 440) / (490 - 440), gamma);
            b = 1.0;
        } else if (w >= 490 && w < 510) {
            g = 1.0;
            b = Math.pow(-(w - 510) / (510 - 490), gamma);
        } else if (w >= 510 && w < 580) {
            r = Math.pow((w - 510) / (580 - 510), gamma);
            g = 1.0;
        } else if (w >= 580 && w < 645) {
            r = 1.0;
            g = Math.pow(-(w - 645) / (645 - 580), gamma);
        } else if (w >= 645 && w <= 750) {
            attenuation = 0.3 + 0.7 * (750 - w) / (750 - 645);
            r = Math.pow(attenuation, gamma);
        }
        return [r * 255, g * 255, b * 255, alpha];
    }

    // ------------------------------------------------------------------
    // Unit conversions (pure display math).
    // ------------------------------------------------------------------
    function nmToCm1(nm) { return CM1_PER_EV_NM / nm; }
    function cm1ToNm(cm1) { return CM1_PER_EV_NM / cm1; }
    function nmToEv(nm) { return EV_NM / nm; }
    function evToNm(ev) { return EV_NM / ev; }

    // Raman shift (cm^-1) -> excitation wavelength; lambda0 in nm.
    function ramanShiftToNm(shift, lambda0) {
        var absolute = CM1_PER_EV_NM / lambda0 - shift;
        return absolute > 0 ? CM1_PER_EV_NM / absolute : NaN;
    }
    function nmToRamanShift(nm, lambda0) {
        return CM1_PER_EV_NM / lambda0 - CM1_PER_EV_NM / nm;
    }

    // Y conversions: native value -> target mode.
    function convertY(values, nativeMode, target) {
        var n = values.length;
        var out = new Array(n);
        var i, v;
        if (nativeMode === target) {
            for (i = 0; i < n; i++) out[i] = values[i];
            return out;
        }
        for (i = 0; i < n; i++) {
            v = values[i];
            if (nativeMode === "transmittance" && target === "absorbance") {
                // native transmittance (fraction or %) -> absorbance
                var t = v > 1 ? v / 100 : v; // %T -> fraction
                out[i] = t > 0 ? -Math.log10(t) : NaN;
            } else if (nativeMode === "absorbance" && target === "transmittance") {
                out[i] = Math.pow(10, -v) * 100; // fraction -> %T
            } else {
                out[i] = v;
            }
        }
        return out;
    }

    function nativeYMode(s) {
        var unit = (s.y.unit || "").toLowerCase();
        var kind = (s.y.label || "").toLowerCase();
        if (kind.indexOf("transmittance") >= 0 || unit.indexOf("%") >= 0 ||
            unit.indexOf("transmittance") >= 0) {
            return "transmittance";
        }
        if (kind.indexOf("absorbance") >= 0 || unit.indexOf("absorbance") >= 0) {
            return "absorbance";
        }
        return "other";
    }

    // ------------------------------------------------------------------
    // X axis transformation. Returns {values, ascending} with values
    // sorted ascending for plotting (source arrays may be descending in
    // the converted frames, e.g. cm^-1 from nm).
    // ------------------------------------------------------------------
    function convertX(values, mode, s, payload, options) {
        var n = values.length;
        var out = new Array(n);
        var unit = (s.x.unit || "").toLowerCase();
        var kind = (s.x.label || "").toLowerCase();
        var nativeIsNm = unit === "nm" || kind.indexOf("wavelength") >= 0;
        var nativeIsShift = kind.indexOf("raman") >= 0 || unit.indexOf("cm") === 0;
        var nativeIsKev = unit === "kev" || kind.indexOf("energy") >= 0;
        var nativeIs2Theta = kind.indexOf("two_theta") >= 0 ||
            kind.indexOf("2theta") >= 0 || unit === "deg";
        var lambda0 = (options && options.excitation_nm != null)
            ? Number(options.excitation_nm)
            : (s.excitation_nm || payload.excitation_nm || 532);
        var i, v;
        if (mode === "native" || mode === null || mode === undefined) {
            for (i = 0; i < n; i++) out[i] = values[i];
        } else if (mode === "nm") {
            if (nativeIsShift) {
                for (i = 0; i < n; i++) out[i] = ramanShiftToNm(values[i], lambda0);
            } else if (nativeIsKev) {
                for (i = 0; i < n; i++) out[i] = NaN; // meaningless for XRF
            } else {
                for (i = 0; i < n; i++) out[i] = values[i];
            }
        } else if (mode === "cm^-1") {
            if (nativeIsNm) {
                for (i = 0; i < n; i++) out[i] = nmToCm1(values[i]);
            } else if (nativeIsShift) {
                for (i = 0; i < n; i++) out[i] = values[i];
            } else {
                for (i = 0; i < n; i++) out[i] = values[i];
            }
        } else if (mode === "eV") {
            if (nativeIsNm) {
                for (i = 0; i < n; i++) out[i] = nmToEv(values[i]);
            } else if (nativeIsShift) {
                for (i = 0; i < n; i++) out[i] = nmToEv(cm1ToNm(values[i]));
            } else {
                for (i = 0; i < n; i++) out[i] = values[i];
            }
        } else if (mode === "canal") {
            out = canalValues(s, values);
        } else if (mode === "2theta") {
            for (i = 0; i < n; i++) out[i] = values[i];
        } else if (mode === "d") {
            // Bragg: d = lambda / (2 sin(theta)), theta = 2theta / 2 (deg).
            // lambda in Angstrom comes with the measurement (tube read in
            // the file, editable); without it the conversion is impossible:
            // the series is excluded (NaN), never guessed.
            var lambdaA = (s && s.wavelength_a != null) ? Number(s.wavelength_a) : NaN;
            for (i = 0; i < n; i++) {
                if (!nativeIs2Theta || !isFinite(lambdaA) || lambdaA <= 0) { out[i] = NaN; continue; }
                var theta = values[i] * Math.PI / 360;  // (2theta/2) in radians
                var sine = Math.sin(theta);
                out[i] = Math.abs(sine) < 1e-12 ? NaN : lambdaA / (2 * sine);
            }
        } else {
            for (i = 0; i < n; i++) out[i] = values[i];
        }
        return out;
    }

    // keV -> canal via the MCA calibration table (inverse linear
    // interpolation); without calibration, channels are indices.
    function canalValues(s, kevValues) {
        var ch = s.options && s.options.channels;
        if (!ch) return kevValues.slice();
        if (ch.fallback_index || !ch.points || ch.points.length < 2) {
            var idx = [];
            for (var i = 0; i < kevValues.length; i++) idx.push(i);
            return idx;
        }
        var pts = ch.points.slice().sort(function (a, b) { return a[1] - b[1]; });
        return kevValues.map(function (e) {
            if (e <= pts[0][1]) {
                var d = pts[0][1] - pts[1][1];
                return d === 0 ? pts[0][0] : pts[0][0] + (e - pts[0][1]) * (pts[1][0] - pts[0][0]) / d;
            }
            if (e >= pts[pts.length - 1][1]) return interpolateLast(pts, e);
            for (var i = 0; i < pts.length - 1; i++) {
                if (e >= pts[i][1] && e <= pts[i + 1][1]) {
                    var span = pts[i + 1][1] - pts[i][1];
                    return span === 0 ? pts[i][0]
                        : pts[i][0] + (e - pts[i][1]) * (pts[i + 1][0] - pts[i][0]) / span;
                }
            }
            return NaN;
        });
    }

    function interpolateLast(pts, e) {
        var n = pts.length;
        var d = pts[n - 1][1] - pts[n - 2][1];
        return d === 0 ? pts[n - 1][0]
            : pts[n - 1][0] + (e - pts[n - 1][1]) * (pts[n - 1][0] - pts[n - 2][0]) / d;
    }

    // ------------------------------------------------------------------
    // Normalisation (on the displayed curves, within the chosen bounds
    // expressed in the displayed axis unit).
    // ------------------------------------------------------------------
    function normalize(values, xValues, mode, bounds) {
        if (!mode || mode === "none" || !values.length) return values;
        var x0 = bounds && isFinite(bounds[0]) ? bounds[0] : -Infinity;
        var x1 = bounds && isFinite(bounds[1]) ? bounds[1] : Infinity;
        var i, xmin = Infinity, xmax = -Infinity, area = 0;
        for (i = 0; i < values.length; i++) {
            if (!isFinite(values[i]) || !isFinite(xValues[i])) continue;
            if (xValues[i] < x0 || xValues[i] > x1) continue;
            if (values[i] < xmin) xmin = values[i];
            if (values[i] > xmax) xmax = values[i];
        }
        if (xmin === Infinity) return values; // empty window: leave as is
        var out = new Array(values.length);
        if (mode === "min") {
            for (i = 0; i < values.length; i++) out[i] = values[i] - xmin;
        } else if (mode === "max") {
            if (xmax === 0) return values;
            for (i = 0; i < values.length; i++) out[i] = values[i] / xmax;
        } else if (mode === "min_max") {
            // "Soustraire le minimum puis normaliser l'intensité à 1",
            // in one pass: the curve is mapped to [0, 1].
            if (!(xmax - xmin > 0)) return values; // flat window: leave as is
            for (i = 0; i < values.length; i++) {
                out[i] = (values[i] - xmin) / (xmax - xmin);
            }
        } else if (mode === "area") {
            for (i = 0; i < values.length - 1; i++) {
                if (isFinite(values[i]) && isFinite(values[i + 1]) &&
                    isFinite(xValues[i]) && isFinite(xValues[i + 1]) &&
                    xValues[i] >= x0 && xValues[i] <= x1 &&
                    xValues[i + 1] >= x0 && xValues[i + 1] <= x1) {
                    area += (values[i] + values[i + 1]) / 2 * Math.abs(xValues[i + 1] - xValues[i]);
                }
            }
            if (!area) return values;
            for (i = 0; i < values.length; i++) out[i] = values[i] / area;
        } else {
            for (i = 0; i < values.length; i++) out[i] = values[i];
        }
        return out;
    }

    // ------------------------------------------------------------------
    // Defaults per analysis type.
    // ------------------------------------------------------------------
    function defaultOptions(payload) {
        var analysis = payload.analysis;
        var options = {
            show_raw: false,           // raw/processed toggle (default: traite)
            legend: true,              // "Légende" checkbox in the windows
            x_mode: "native",
            y_mode: "native",
            normalize: "none",
            norm_bounds: null,         // [x0, x1] in the displayed axis unit
            rainbow: false,
            excitation_nm: null,       // null -> per-series / payload default
            wavelength_filter: null,   // 2theta mode: only this tube lambda
        };
        if (analysis === "oas") {
            options.x_mode = "nm";
            options.y_mode = "absorbance";
        } else if (analysis === "raman") {
            options.x_mode = "cm^-1";
        } else if (analysis === "xrf") {
            options.x_mode = "keV";
        }
        return options;
    }

    // ------------------------------------------------------------------
    // Axis titles.
    // ------------------------------------------------------------------
    var AXIS_TITLES = {
        "nm": "Longueur d'onde (nm)",
        "cm^-1": "Décalage Raman (cm⁻¹)",
        "eV": "Énergie (eV)",
        "keV": "Énergie (keV)",
        "canal": "Canal",
        "2theta": "2\u03b8 (deg)",
        "d": "d (\u00c5)",
        "native": "",
    };

    // Display labels are French literals; the caller may pass a
    // ``labels`` map ({french: translated}) in the options to localize
    // them (Qt app via i18n, HTML export via AR_LABELS).
    function labelOf(options, fr) {
        return (options && options.labels && options.labels[fr]) || fr;
    }

    // Axis title, adjusted by analysis type: in cm^-1 the Raman window
    // shows a Raman shift while the OAS window shows an absolute
    // wavenumber.
    function xTitle(payload, options, series) {
        if (options.x_mode === "cm^-1" && payload.analysis === "oas") {
            return labelOf(options, "Nombre d'onde (cm⁻¹)");
        }
        if (AXIS_TITLES[options.x_mode] !== undefined) {
            return labelOf(options, AXIS_TITLES[options.x_mode]);
        }
        return (series && series.x && series.x.unit) || "";
    }

    function yTitle(payload, options, s) {
        var native = s ? nativeYMode(s) : "other";
        var convertible = native === "absorbance" || native === "transmittance";
        if (payload.analysis === "oas" && convertible) {
            if (options.y_mode === "transmittance") return labelOf(options, "Transmittance (%)");
            if (options.y_mode === "absorbance") return labelOf(options, "Absorbance");
        }
        var unit = s && s.y && s.y.unit ? s.y.unit : "";
        return unit
            ? labelOf(options, "Intensité ({unit})").replace("{unit}", unit)
            : labelOf(options, "Intensité");
    }

    // ------------------------------------------------------------------
    // Dual nm top axis for the OAS window in cm^-1 or eV mode.
    // ------------------------------------------------------------------
    function dualAxisLayout(payload, options, xmin, xmax) {
        var isSpectral = payload.analysis === "oas" &&
            (options.x_mode === "cm^-1" || options.x_mode === "eV");
        if (!isSpectral || !isFinite(xmin) || !isFinite(xmax)) return null;
        // Values in nm covered by the current (reversed) spectral range:
        // the smallest spectral value corresponds to the largest nm.
        var nmLow = xMaxToNm(Math.max(xmin, xmax), options.x_mode);
        var nmHigh = xMaxToNm(Math.min(xmin, xmax), options.x_mode);
        if (!isFinite(nmLow) || !isFinite(nmHigh)) return null;
        var span = Math.abs(nmHigh - nmLow);
        if (!(span > 0)) return null;
        var step = niceStep(span);
        // Safety net: a degenerate range (e.g. the 0..1 fallback used when
        // no curve is plottable, or x=0 converted to an infinite spectral
        // value) must never generate an unbounded tick loop -- the ticks
        // array would grow until the JS engine raises
        // "RangeError: Invalid array length" and the whole window goes
        // blank. Cap the tick count instead.
        if (span / step > 60) {
            step = Math.max(1000, Math.ceil(span / 60 / 1000) * 1000);
        }
        var ticks = [];
        for (var nm = Math.ceil(nmLow / step) * step; nm <= nmHigh; nm += step) {
            ticks.push(nm);
        }
        var values = ticks.map(function (nm) {
            return options.x_mode === "eV" ? nmToEv(nm) : nmToCm1(nm);
        });
        var labels = ticks.map(function (nm) { return String(nm); });
        return {
            title: { text: labelOf(options, "Longueur d'onde (nm)"), standoff: 8 },
            overlaying: "x",
            side: "top",
            showgrid: false,
            zeroline: false,
            showline: true,
            mirror: false,
            ticks: "outside",
            tickvals: values,
            ticktext: labels,
            range: [Math.min.apply(null, values), Math.max.apply(null, values)],
        };
    }

    function xMaxToNm(v, mode) {
        // Convert the current spectral value back to nm (min side).
        return mode === "eV" ? evToNm(v) : cm1ToNm(v);
    }

    function niceStep(span) {
        var candidates = [5, 10, 20, 25, 50, 100, 200, 250, 500];
        for (var i = 0; i < candidates.length; i++) {
            if (span / candidates[i] <= 12) return candidates[i];
        }
        return 1000;
    }

    // ------------------------------------------------------------------
    // Rainbow band: thin colored shapes pinned to the top of the plot
    // area (port of SpectreVIScm: 5% of the y amplitude, clipped to the
    // visible x range, only where 350-850 nm intersects it).
    // ------------------------------------------------------------------
    function rainbowShapes(payload, options, xmin, xmax) {
        if (!options.rainbow || payload.analysis !== "oas") return [];
        // Visible x range in nm (identity in nm mode).
        var nmA = xToNm(xmin, options, payload);
        var nmB = xToNm(xmax, options, payload);
        var lo = Math.min(nmA, nmB), hi = Math.max(nmA, nmB);
        lo = Math.max(lo, RAINBOW_UV_NM);
        hi = Math.min(hi, RAINBOW_IR_NM);
        if (!(hi > lo)) return [];
        var shapes = [];
        var width = (hi - lo) / RAINBOW_SAMPLES;
        for (var i = 0; i < RAINBOW_SAMPLES; i++) {
            var nm = lo + i * width;
            var rgb = wavelengthToRgb(nm + width / 2);
            if (rgb[3] <= 0) continue; // outside the visible band
            var x0 = toAxisValue(nm, options);
            var x1 = toAxisValue(nm + width, options);
            shapes.push({
                type: "rect",
                xref: "x",
                yref: "paper",
                x0: Math.min(x0, x1),
                x1: Math.max(x0, x1),
                y0: 0.95,
                y1: 1.0,
                fillcolor: "rgba(" +
                    Math.round(rgb[0]) + "," + Math.round(rgb[1]) + "," +
                    Math.round(rgb[2]) + "," + (0.8 * rgb[3]).toFixed(3) + ")",
                line: { width: 0 },
                layer: "above",
            });
        }
        return shapes;
    }

    function xToNm(value, options, payload) {
        if (options.x_mode === "native" || options.x_mode === "nm") return value;
        if (options.x_mode === "cm^-1") return cm1ToNm(value);
        if (options.x_mode === "eV") return evToNm(value);
        return NaN; // canal: no spectral meaning
    }

    function toAxisValue(nm, options) {
        if (options.x_mode === "cm^-1") return nmToCm1(nm);
        if (options.x_mode === "eV") return nmToEv(nm);
        return nm;
    }

    // ------------------------------------------------------------------
    // Trace construction for one series.
    // ------------------------------------------------------------------
    function isConnected(values) {
        return values.length > 0;
    }

    // Build the Plotly trace of one series. Returns {trace: {...}} on
    // success or {message: "..."} when the series cannot be displayed:
    // a broken series must degrade into a status message, never abort
    // the whole figure (a thrown error leaves the window permanently
    // blank, so every step here is guarded).
    function seriesData(payload, options, s, colors, index) {
        var xs = s && s.x && Array.isArray(s.x.values) ? s.x.values : null;
        var ys = s && s.y && Array.isArray(s.y.values) ? s.y.values : null;
        if (!xs || !ys) {
            return { message: ((s && s.label) || "série") + " : données x/y absentes" };
        }
        var x, y;
        try {
            x = convertX(xs, options.x_mode, s, payload, options);
            var nativeY = nativeYMode(s);
            var convertible = nativeY === "absorbance" || nativeY === "transmittance";
            var yTarget = options.y_mode;
            if (yTarget !== "native" && !convertible) yTarget = "native";
            y = convertY(ys, nativeY, yTarget);
            var bounds = options.norm_bounds;
            y = normalize(y, x, options.normalize, bounds);
        } catch (err) {
            return { message: ((s && s.label) || "série") + " : conversion impossible (" +
                (err && err.message ? err.message : err) + ")" };
        }
        // Keep only plottable (finite) pairs. Raw acquisitions routinely
        // contain detector glitches (x <= 0, saturations, NaN) that would
        // otherwise break plotting or silently corrupt the x range.
        var fx = [], fy = [];
        for (var i = 0; i < x.length && i < y.length; i++) {
            if (isFinite(x[i]) && isFinite(y[i])) {
                fx.push(x[i]);
                fy.push(y[i]);
            }
        }
        if (!fx.length) {
            return { message: ((s && s.label) || "série") + " : aucune valeur affichable" };
        }

        var name = s.label;  // no raw/processed status in the legend: the
        // toggle button already tells the current mode

        var trace = {
            type: "scatter",
            mode: "lines",
            x: fx,
            y: fy,
            name: name,
            legendgroup: s.id,
            line: { color: colors[index % colors.length], width: 1.5 },
            hovertemplate: s.label + "<br>" + "%{x:.4g} — %{y:.4g}<extra></extra>",
            meta: { id: s.id, zone_id: s.zone_id },
        };
        return { trace: trace };
    }

    var PALETTE = [
        "#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e",
        "#17becf", "#8c564b", "#e377c2", "#bcbd22", "#7f7f7f",
    ];

    // ------------------------------------------------------------------
    // Public API.
    // ------------------------------------------------------------------
    function render(container, payload, options) {
        var opts = Object.assign(defaultOptions(payload), options || {});
        _state.set(container, { payload: payload, options: opts });
        draw(container);
    }

    function update(container, options) {
        var st = _state.get(container);
        if (!st) return;
        st.options = Object.assign({}, st.options, options || {});
        draw(container);
    }

    // A status/notice line shown inside the chart container when nothing
    // is plottable (or when drawing itself failed). Written through the
    // DOM so both the Qt page and the future HTML export behave alike.
    function showNotice(container, text) {
        // Purge Plotly's internal graph state BEFORE wiping the DOM:
        // leaving stale internal references on a div whose children were
        // removed made the next Plotly.react() rebuild the plot against
        // dead state (blank canvas in QtWebEngine after returning from
        // the "no data" mode, with fatal GPU-context errors on Windows).
        try {
            if (typeof Plotly !== "undefined" && Plotly.purge) {
                Plotly.purge(container);
            }
        } catch (err) { /* never block the notice on a purge failure */ }
        container.innerHTML = "";
        var notice = document.createElement("div");
        notice.className = "ar-empty";
        notice.textContent = text;
        container.appendChild(notice);
    }

    // ------------------------------------------------------------------
    // Selection feedback: clicking a curve notifies the host application
    // through a generic, engine-agnostic hook. The Qt desktop host
    // decodes a tagged console message (no QWebChannel dependency, and
    // NO navigation: a navigation would repaint the page and make the
    // graph flicker at every click). The future self-contained HTML
    // export can declare window.ArtworkReportHost instead to highlight
    // the zone in the photo. Without any host, a click logs one line
    // and that is all.
    // ------------------------------------------------------------------
    var SELECTION_TAG = "__AR_SELECT__";

    function notifySelection(id, zoneId) {
        try {
            var host = window.ArtworkReportHost;
            if (host && typeof host.measurementSelected === "function") {
                host.measurementSelected(String(id || ""), String(zoneId || ""));
                return;
            }
            // Console fallback: caught by the Qt host, ignored elsewhere.
            console.log(SELECTION_TAG + String(id || "") + "|" + String(zoneId || ""));
        } catch (err) { /* a click must never break rendering */ }
    }

    function attachClickHandler(container) {
        if (!container || !container.on) return;
        // Idempotent: a re-render replaces the handler so it never fires
        // twice for one click (Plotly keeps old listeners across react).
        if (container.removeAllListeners) {
            container.removeAllListeners("plotly_click");
        }
        container.on("plotly_click", function (event) {
            var pt = event && event.points && event.points[0];
            if (!pt) return;
            var meta = (pt.data && pt.data.meta) || pt.meta;
            if (meta) notifySelection(meta.id, meta.zone_id);
        });
    }

    function draw(container) {
        var st = _state.get(container);
        if (!st || typeof Plotly === "undefined") return;
        // A display bug must never leave the window permanently blank:
        // show the error inline instead and stay ready for the next
        // render/update (the previous behaviour -- an uncaught error
        // aborting before Plotly.react, with no visible message -- is
        // exactly what made a failed toggle look like "nothing works
        // anymore").
        try {
            _draw(container, st.payload, st.options);
        } catch (err) {
            showNotice(container, "Erreur d'affichage : " +
                (err && err.message ? err.message : String(err)));
        }
    }

    function _draw(container, payload, options) {
        var visible = payload.series.filter(function (s) {
            if (options.show_raw) {
                if (s.status !== "raw") return false;
            } else if (s.status === "raw") {
                return false; // processed or interpreted
            }
            // 2theta axis: only the diffractograms of the selected tube
            // wavelength group (mixing tubes on one 2theta axis is
            // meaningless); in d every wavelength compares, no filtering.
            if (options.x_mode === "2theta" && options.wavelength_filter != null) {
                var wl = Number(s.wavelength_a);
                if (!isFinite(wl) || Math.abs(wl - Number(options.wavelength_filter)) > 1e-9) {
                    return false;
                }
            }
            return true;
        });

        var traces = [];
        var messages = [];
        var plotable = [];
        visible.forEach(function (s) {
            if (s.ok) plotable.push(s);
            else messages.push((s.label || "série") + " : " + s.error);
        });

        plotable.forEach(function (s, i) {
            var built = seriesData(payload, options, s, PALETTE, i);
            if (built.trace) traces.push(built.trace);
            else messages.push(built.message);
        });

        // Determine the x range for the rainbow + dual axis.
        var xmin = Infinity, xmax = -Infinity;
        traces.forEach(function (t) {
            for (var i = 0; i < t.x.length; i++) {
                if (!isFinite(t.x[i]) || !isFinite(t.y[i])) continue;
                if (t.x[i] < xmin) xmin = t.x[i];
                if (t.x[i] > xmax) xmax = t.x[i];
            }
        });
        if (xmin === Infinity) { xmin = 0; xmax = 1; }

        var xTitleText = xTitle(payload, options, plotable[0]);

        var dual = dualAxisLayout(payload, options, xmin, xmax);
        // The extra top margin only makes sense when the dual nm scale
        // is actually displayed (OAS in cm^-1/eV): without it the reserved
        // band shows up as blank space above the plot (Raman, XRF, OAS nm).
        var topMargin = dual ? 46 : 24;

        var layout = {
            margin: { l: 68, r: 24, t: topMargin, b: 52 },
            showlegend: options.legend !== false && traces.length > 1,
            legend: { orientation: "v" },
            hovermode: "closest",
            xaxis: {
                title: { text: xTitleText, standoff: 10 },
                autorange: true,
            },
            yaxis: {
                title: { text: yTitle(payload, options, plotable[0]) },
                autorange: true,
            },
            shapes: rainbowShapes(payload, options, xmin, xmax),
        };

        if (dual) layout.xaxis2 = dual;

        Plotly.react(container, traces, layout, {
            responsive: true,
            displaylogo: false,
            modeBarButtonsToRemove: ["lasso2d", "select2d"],
        }).then(function () {
            attachClickHandler(container);
            if (traces.length === 0) {
                showNotice(container, messages.length
                    ? messages.join(" — ")
                    : "Aucune mesure à afficher pour ce mode. Cliquez un point "
                      + "de mesure sur la photo (ou une mesure dans la fenêtre "
                      + "« Zone d'analyse ») ; les mesures sans point des zones "
                      + "visibles s'affichent automatiquement.");
            } else {
                // Drop a stale "empty" notice so a plain container is left
                // to Plotly.react (a leftover notice would otherwise float
                // above the curves after recovering from an empty state).
                var stale = container.querySelector
                    && container.querySelector(".ar-empty");
                if (stale && stale.remove) stale.remove();
            }
        });

        // Keep the rainbow aligned when the user zooms or pans.
        container.removeAllListeners && container.removeAllListeners("plotly_relayout");
        container.on("plotly_relayout", function (event) {
            var r = event && event["xaxis.range[0]"] != null
                ? [event["xaxis.range[0]"], event["xaxis.range[1]"]]
                : (event && event.xaxis && event.xaxis.range
                    ? event.xaxis.range : null);
            if (!r) return;
            var shapes = rainbowShapes(payload, options, r[0], r[1]);
            var dualNew = dualAxisLayout(payload, options, r[0], r[1]);
            var patch = { shapes: shapes };
            if (dualNew) patch.xaxis2 = dualNew; else patch.xaxis2 = null;
            Plotly.relayout(container, patch);
        });
    }

    global.ArtworkReportSpectra = {
        render: render,
        update: update,
        // exposed for tests / advanced hosts
        _internals: {
            wavelengthToRgb: wavelengthToRgb,
            nmToCm1: nmToCm1, cm1ToNm: cm1ToNm,
            nmToEv: nmToEv, evToNm: evToNm,
            ramanShiftToNm: ramanShiftToNm, nmToRamanShift: nmToRamanShift,
            convertX: convertX, convertY: convertY, normalize: normalize,
            canalValues: canalValues, defaultOptions: defaultOptions,
        },
    };
})(typeof window !== "undefined" ? window : this);
