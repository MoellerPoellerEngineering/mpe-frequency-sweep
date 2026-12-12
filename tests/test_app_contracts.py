import os
import tempfile
import unittest

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from fs_sweep_app_spline import (
    SweepSheet,
    _sheet_from_dataframe,
    build_x_over_r_spline,
    build_z_spline,
    _line_plot_header_title,
    _local_workbook_cache_stamp,
    build_rx_scatter_animated,
    load_fs_sweep_xlsx_cached,
)
from preselection_shortlist import _compute_harmonic_max_points, _sheet_metadata


class AppContractTests(unittest.TestCase):
    def test_derived_lines_match_frequency_not_row_number(self):
        r = SweepSheet(np.array([100., 50., 150.]), ("A",), np.array([[5.], [3.], [8.]]))
        x = SweepSheet(np.array([50., 150., 100.]), ("A",), np.array([[4.], [15.], [12.]]))
        for builder, expected in [(build_z_spline, [13., 5., 17.]),
                                  (build_x_over_r_spline, [12/5, 4/3, 15/8])]:
            fig = builder(r, x, ["A"], 50, 500, "Positive", .5, 80, False, False, True, 800, {})[0]
            np.testing.assert_array_equal(fig.data[0].x, r.frequency_hz)
            np.testing.assert_allclose(fig.data[0].y, expected)
        np.testing.assert_array_equal(x.values[:, 0], [4., 15., 12.])

    def test_unpaired_frequencies_are_not_broadcast_or_paired_by_position(self):
        r = SweepSheet(np.array([50., 100.]), ("A",), np.array([[3.], [5.]]))
        for fx in ([50.], [50., 101.], [50., 50.]):
            x = SweepSheet(np.array(fx), ("A",), np.ones((len(fx), 1)))
            for builder in (build_z_spline, build_x_over_r_spline):
                with self.assertRaisesRegex(ValueError, "matching frequencies"):
                    builder(r, x, ["A"], 50, 500, "Positive", .5, 80, False, False, True, 800, {})

    def test_numeric_excel_header_retains_case_identity(self):
        frame = pd.DataFrame({"Frequency": [50, 100], 42: [3, 5]})
        sheet = _sheet_from_dataframe(frame, "R1")
        self.assertEqual(sheet.case_ids, ("42",))
        np.testing.assert_array_equal(sheet.values[:, 0], [3., 5.])
        frame["42"] = [4, 12]
        with self.assertRaisesRegex(ValueError, "ambiguous case IDs"):
            _sheet_from_dataframe(frame, "R1")

    def test_sheet_metadata_keeps_the_compact_value_matrix(self):
        sheet = SweepSheet(
            frequency_hz=np.asarray([50.0, 100.0]),
            case_ids=("A",),
            values=np.asarray([[1.0], [2.0]], dtype=np.float32),
        )

        _freq, _case_ids, values = _sheet_metadata(sheet, "R1")

        self.assertIs(values, sheet.values)
        self.assertEqual(values.dtype, np.float32)

    def test_harmonic_points_accept_reused_band_indices(self):
        freq = np.asarray([100.0, 110.0, 120.0, 150.0])
        r_map = {"A": np.asarray([1.0, 2.0, 3.0, 4.0])}
        x_map = {"A": np.asarray([-2.0, -3.0, -4.0, 5.0])}

        band_indices, _all_points = _compute_harmonic_max_points(
            freq, r_map, x_map, ["A"], 50.0, range(2, 4)
        )
        _fresh_bands, fresh_capacitive = _compute_harmonic_max_points(
            freq, r_map, x_map, ["A"], 50.0, range(2, 4), capacitive_only=True
        )
        reused_bands, reused_capacitive = _compute_harmonic_max_points(
            freq,
            r_map,
            x_map,
            ["A"],
            50.0,
            range(2, 4),
            capacitive_only=True,
            band_indices=band_indices,
        )

        self.assertEqual(set(reused_bands), set(band_indices))
        self.assertEqual(reused_capacitive, fresh_capacitive)

    def test_scatter_metadata_matches_slider_trace_contract(self):
        freq = np.asarray([60.0, 120.0, 180.0])
        r_sheet = SweepSheet(freq, ("A", "B"), np.asarray([[1.0, 4.0], [2.0, 5.0], [3.0, 6.0]]))
        x_sheet = SweepSheet(freq, ("A", "B"), np.asarray([[-1.0, -4.0], [-2.0, -5.0], [-3.0, -6.0]]))

        fig, step_count = build_rx_scatter_animated(
            r_sheet,
            x_sheet,
            ["A", "B"],
            "Positive",
            60.0,
            {"A": "#000000", "B": "#ffffff"},
            plot_height=400,
            use_auto_width=False,
            figure_width_px=1000,
        )

        contract = fig.layout.meta["rx_single_trace"]
        self.assertEqual(step_count, 3)
        self.assertEqual(fig.layout.height, 600)
        self.assertEqual(contract["freq_hz"], [60.0, 120.0, 180.0])
        self.assertEqual(contract["point_count"], 2)
        self.assertEqual(contract["frequency_readout_annotation_index"], 0)
        self.assertEqual(fig.layout.sliders[0].active, 2)
        self.assertFalse(fig.layout.sliders[0].currentvalue.visible)
        self.assertEqual(fig.layout.sliders[0].y, -0.16)
        self.assertEqual(fig.layout.sliders[0].yanchor, "top")
        self.assertEqual(fig.layout.annotations[0].y, -0.135)
        self.assertEqual([step.label for step in fig.layout.sliders[0].steps], ["60", "120", "180"])
        self.assertEqual([annotation.text for annotation in fig.layout.annotations], ["Frequency (Hz): 180.0"])
        self.assertEqual(len(contract["x_flat"]), step_count * contract["point_count"])
        self.assertEqual(len(contract["y_flat"]), step_count * contract["point_count"])
        self.assertEqual(len(fig.data[0].x), contract["point_count"])
        self.assertLessEqual(fig.layout.xaxis.range[0], 1.0)
        self.assertGreaterEqual(fig.layout.xaxis.range[1], 6.0)

    def test_scatter_accepts_a_larger_normal_mode_height_factor(self):
        freq = np.asarray([60.0, 120.0, 180.0])
        r_sheet = SweepSheet(freq, ("A",), np.asarray([[1.0], [2.0], [3.0]]))
        x_sheet = SweepSheet(freq, ("A",), np.asarray([[-1.0], [-2.0], [-3.0]]))

        fig, _step_count = build_rx_scatter_animated(
            r_sheet,
            x_sheet,
            ["A"],
            "Positive",
            60.0,
            {"A": "#000000"},
            plot_height=400,
            use_auto_width=False,
            figure_width_px=1000,
            scatter_height_factor=1.8,
        )

        self.assertEqual(fig.layout.height, 720)

    def test_selection_mode_uses_a_short_plot_header(self):
        fig = go.Figure()
        fig.update_layout(yaxis_title="X1 (Ohm)", meta={"f_base": 60.0})
        item = {"kind": "x", "fig": fig}

        self.assertEqual(_line_plot_header_title(item), "X1 (Ohm) vs harmonic number (60 Hz base)")
        self.assertEqual(_line_plot_header_title(item, compact=True), "X1 (Ohm) vs harmonic")

    def test_cached_loader_refreshes_when_the_local_workbook_stamp_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "sweep.xlsx")
            self._write_workbook(path, 1.0)
            load_fs_sweep_xlsx_cached.clear()
            first_stamp = _local_workbook_cache_stamp(path)
            first = load_fs_sweep_xlsx_cached(path, first_stamp)

            self._write_workbook(path, 9.0)
            second_stat = os.stat(path)
            next_mtime_ns = max(second_stat.st_mtime_ns + 1, first_stamp[0] + 1)
            os.utime(path, ns=(next_mtime_ns, next_mtime_ns))
            second_stamp = _local_workbook_cache_stamp(path)
            second = load_fs_sweep_xlsx_cached(path, second_stamp)

            self.assertNotEqual(first_stamp, second_stamp)
            self.assertEqual(float(first["R1"].values[0, 0]), 1.0)
            self.assertEqual(float(second["R1"].values[0, 0]), 9.0)
            load_fs_sweep_xlsx_cached.clear()

    @staticmethod
    def _write_workbook(path, value):
        frame = pd.DataFrame({"Frequency (Hz)": [50.0, 100.0], "A": [value, value + 1.0]})
        with pd.ExcelWriter(path) as writer:
            frame.to_excel(writer, sheet_name="R1", index=False)
            frame.to_excel(writer, sheet_name="X1", index=False)


if __name__ == "__main__":
    unittest.main()
