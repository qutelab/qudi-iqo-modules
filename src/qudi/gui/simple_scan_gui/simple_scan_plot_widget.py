# -*- coding: utf-8 -*-
"""
Plot widget for SimpleScanGui containing:
  - A 1-D interactive average plot (InteractivePlot)
  - A 2-D raw scan image (DataImageItem + ColorBarWidget)

Copyright (c) 2021, the qudi developers. See the AUTHORS.md file at the top-level directory of this
distribution and on <https://github.com/Ulm-IQO/qudi-iqo-modules/>

This file is part of qudi.

Qudi is free software: you can redistribute it and/or modify it under the terms of
the GNU Lesser General Public License as published by the Free Software Foundation,
either version 3 of the License, or (at your option) any later version.

Qudi is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public License along with qudi.
If not, see <https://www.gnu.org/licenses/>.
"""

__all__ = ('SimpleScanPlotWidget',)

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets
from qudi.gui import gui_classes as gc

from qudi.util.widgets.plotting.plot_item import DataImageItem
from qudi.util.widgets.plotting.colorbar import ColorBarWidget
from qudi.util.interactivePlotAM import InteractivePlot


class SimpleScanPlotWidget(QtWidgets.QWidget):
    """
    Combined widget containing:
      - Channel X/Y axis selectors
      - An InteractivePlot showing averaged signal data
      - A 2-D image plot showing raw per-scan data with a colour bar
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        main_layout = QtWidgets.QGridLayout()
        self.setLayout(main_layout)

        # ── Channel selector row ──────────────────────────────────────────────
        selector_layout = QtWidgets.QHBoxLayout()

        x_axis_label = QtWidgets.QLabel('X Axis:')
        x_axis_label.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter
        )
        selector_layout.addWidget(x_axis_label)
        self.x_channel_combo = QtWidgets.QComboBox()
        self.x_channel_combo.setMinimumWidth(140)
        self.x_channel_combo.setToolTip('Column to use as the x-axis in the average plot')
        selector_layout.addWidget(self.x_channel_combo)

        selector_layout.addSpacing(16)

        y_axis_label = QtWidgets.QLabel('Y Axis:')
        y_axis_label.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter
        )
        selector_layout.addWidget(y_axis_label)
        self.y_channel_combo = QtWidgets.QComboBox()
        self.y_channel_combo.setMinimumWidth(140)
        self.y_channel_combo.setToolTip('Data channel to display on both plots')
        selector_layout.addWidget(self.y_channel_combo)

        selector_layout.addSpacing(16)
        

        selector_layout.addStretch()
        main_layout.addLayout(selector_layout,0,0,1,2)

        # ── 1-D average (signal) plot ─────────────────────────────────────────
        self.average_plot = InteractivePlot()
        self.average_plot.setLabel('bottom', 'X')
        self.average_plot.setLabel('left', 'Signal')
        self.average_plot.showGrid(x=True, y=True, alpha=0.5)
        self.average_plot.setMinimumHeight(200)
        self._average_legend = self.average_plot.addLegend()
        self._average_legend.setVisible(False)
        self._backward_curve = self.average_plot.plot(pen=pg.mkPen(color=(80, 200, 255), width=1))
        self.average_plot.fit_plot = self.average_plot.plot()
        self.average_plot.fit_plot.setPen(pg.mkPen(color='orange'))
        self._backward_fit_plot = self.average_plot.plot(pen=pg.mkPen(color=(255, 100, 180)))
        main_layout.addWidget(self.average_plot, 1,0)

        fit_layout = QtWidgets.QVBoxLayout()
        main_layout.addLayout(fit_layout, 1,1)
        self.fit_button = gc.QPushButton('Fit signal')
        fit_layout.addWidget(self.fit_button)
        self.fit_model_select = QtWidgets.QComboBox()
        fit_layout.addWidget(self.fit_model_select)
        self.fit_clear_button = gc.QPushButton('Clear fit')
        fit_layout.addWidget(self.fit_clear_button)
        fit_layout.addStretch()

        # ── 2-D raw scan image ────────────────────────────────────────────────

        self._image_widget = pg.PlotWidget()
        self._image_widget.getPlotItem().setContentsMargins(0, 1, 5, 2)
        self._image_item = DataImageItem()
        self._image_widget.addItem(self._image_item)
        # Used instead of the (uniform-pixel) image item when the x points are not evenly spaced,
        # e.g. for a log-scale scan, so that every column sits at its true x position.
        lut = self._image_item.lut
        self._mesh_item = pg.PColorMeshItem(
            colorMap=pg.ColorMap(np.linspace(0, 1, len(lut)), lut)
        )
        self._mesh_item.setVisible(False)
        self._image_widget.addItem(self._mesh_item)
        self._image_widget.setMinimumWidth(100)
        self._image_widget.setMinimumHeight(150)
        self._image_widget.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self._image_widget.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self._image_widget.setLabel('bottom', 'X')
        self._image_widget.setLabel('left', 'Scan Line')
        main_layout.addWidget(self._image_widget, 2,0)

        right_layout = QtWidgets.QVBoxLayout()

        right_layout.addStretch()
        self._colorbar = ColorBarWidget()
        self._colorbar.set_label(text='Signal', unit='')
        self._colorbar.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        if self._colorbar.mode is ColorBarWidget.ColorBarMode.PERCENTILE:
            self._image_item.set_percentiles(self._colorbar.percentiles)
        else:
            self._image_item.set_percentiles(None)
        self._colorbar.sigModeChanged.connect(self._colorbar_mode_changed)
        self._colorbar.sigLimitsChanged.connect(self._colorbar_limits_changed)
        self._colorbar.sigPercentilesChanged.connect(self._colorbar_percentiles_changed)
        right_layout.addWidget(self._colorbar)

        self._normalize_checkbox = QtWidgets.QCheckBox('Line Normalize')
        self._normalize_checkbox.setToolTip(
            'Normalize each scan line of the 2-D image to its row mean.'
        )
        right_layout.addWidget(self._normalize_checkbox)

        main_layout.addLayout(right_layout, 1,1,2,1)

        # ── Align x-axes ──────────────────────────────────────────────────────
        # Fix the left-axis width to the same value on both plots so that the
        # actual data regions start at the same horizontal pixel position.
        _LEFT_AXIS_WIDTH = 60
        self.average_plot.getPlotItem().getAxis('left').setWidth(_LEFT_AXIS_WIDTH)
        self._image_widget.getPlotItem().getAxis('left').setWidth(_LEFT_AXIS_WIDTH)

        # Link x-axes only when the average plot is also showing the independent
        # variable (column 0); update whenever the x-channel selection changes.
        self.x_channel_combo.currentIndexChanged.connect(self._update_x_link)
        self._update_x_link()

        # Internal cache for re-rendering on colorbar setting changes
        self._last_image_data = None
        self._last_x_extent = (0.0, 1.0)
        self._last_x_edges = None
        # Track selected channels to detect when the selection changes
        self._prev_xi = -1
        self._prev_yi = -1

    # ── Channel population ────────────────────────────────────────────────────

    def set_channel_labels(self, labels):
        """
        Populate x/y channel combo boxes.

        Parameters
        ----------
        labels : list[str]
            Human-readable column labels, typically ``logic._data_labels``.
        """
        if not labels:
            return

        x_prev = self.x_channel_combo.currentText()
        y_prev = self.y_channel_combo.currentText()

        self.x_channel_combo.blockSignals(True)
        self.y_channel_combo.blockSignals(True)
        self.x_channel_combo.clear()
        self.y_channel_combo.clear()
        self.x_channel_combo.addItems(labels)
        self.y_channel_combo.addItems(labels)

        x_idx = self.x_channel_combo.findText(x_prev)
        self.x_channel_combo.setCurrentIndex(max(0, x_idx))

        y_idx = self.y_channel_combo.findText(y_prev)
        # Default Y to the last column (usually the primary scanner channel)
        self.y_channel_combo.setCurrentIndex(y_idx if y_idx >= 0 else len(labels) - 1)

        self.x_channel_combo.blockSignals(False)
        self.y_channel_combo.blockSignals(False)

    @property
    def x_channel_index(self):
        return max(0, self.x_channel_combo.currentIndex())

    @property
    def y_channel_index(self):
        return max(0, self.y_channel_combo.currentIndex())

    def _update_x_link(self):
        """Link x-axes iff the average plot is showing the independent variable."""
        if self.x_channel_index == 0:
            self._image_widget.setXLink(self.average_plot)
        else:
            self._image_widget.setXLink(None)


    # ── Data update ───────────────────────────────────────────────────────────

    def set_data(self, signal_data, raw_data, x_extent=None,
                 x_label='X', x_unit='', x0_label='X', x0_unit='',
                 y_label='Signal', y_unit='', x_values=None):
        """
        Refresh both plots.

        Parameters
        ----------
        signal_data : ndarray or None
            Shape ``(n_points, n_channels)`` for a combined average, or
            ``(n_points, n_channels, 2)`` for forward and backward averages.
        raw_data : ndarray or None
            Shape ``(n_scans, n_points, n_channels)`` — all individual scan lines.
        x_extent : (float, float) or None
            Fixed (x_min, x_max) for the image x-axis.  When *None* the range
            is inferred from the recorded x values in ``raw_data``.
        x_label, x_unit : str
            Axis label / unit for the selected x-channel (average plot).
        x0_label, x0_unit : str
            Axis label / unit for column 0 (always used as the 2-D image x-axis).
        y_label, y_unit : str
            Axis labels / units for the selected y-channel.
        x_values : ndarray or None
            The x positions (column 0) of the points in each scan line, e.g.
            ``logic.x_data``.  If they are not evenly spaced the 2-D image places
            each column at its true x position.  When *None* even spacing is assumed.
        """
        xi = self.x_channel_index
        yi = self.y_channel_index

        # Update axis labels
        self.average_plot.setLabel('bottom', x_label, units=x_unit)
        self.average_plot.setLabel('left', y_label, units=y_unit)
        self._image_widget.setLabel('bottom', x0_label, units=x0_unit)
        self._colorbar.set_label(text=y_label, unit=y_unit)

        # ── 1-D average plot ──────────────────────────────────────────────────
        channel_changed = (xi != self._prev_xi) or (yi != self._prev_yi)
        self._prev_xi = xi
        self._prev_yi = yi
        self.update_fit_curve(None)  #If data changes, clear fit plot
        self._average_legend.clear()
        self._average_legend.setVisible(False)
        self._backward_curve.setData([], [])
        valid_shape = (signal_data is not None
                       and signal_data.ndim in (2, 3)
                       and signal_data.shape[1] > max(xi, yi)
                       and (signal_data.ndim == 2 or signal_data.shape[2] == 2))
        if not valid_shape:
            self.average_plot.data = None
        else:
            separate = signal_data.ndim == 3
            curves = signal_data if separate else signal_data[:, :, np.newaxis]
            x_values_valid = []
            for direction in range(curves.shape[2]):
                x_sig = curves[:, xi, direction]
                y_sig = curves[:, yi, direction]
                valid = np.isfinite(x_sig) & np.isfinite(y_sig)
                if direction == 0:
                    self.average_plot.data = (x_sig[valid], y_sig[valid]) if valid.any() else None
                elif valid.any():
                    self._backward_curve.setData(x_sig[valid], y_sig[valid])
                if valid.any():
                    x_values_valid.append(x_sig[valid])

            if separate:
                if self.average_plot._curve is not None:
                    self._average_legend.addItem(self.average_plot._curve, 'Forward')
                self._average_legend.addItem(self._backward_curve, 'Backward')
                self._average_legend.setVisible(True)
            if x_values_valid:
                if channel_changed:
                    self.average_plot.getViewBox().enableAutoRange(axis='y')
                if xi == 0 and x_extent is not None:
                    x_min, x_max = x_extent
                else:
                    x_min = min(values.min() for values in x_values_valid)
                    x_max = max(values.max() for values in x_values_valid)
                self.average_plot.setXRange(float(x_min), float(x_max), padding=0.05)

        # ── 2-D image ─────────────────────────────────────────────────────────
        self._update_image(raw_data, x_extent, x_values)

    def update_fit_curve(self, fit_results=None):
        self.average_plot.fit_plot.setData([], [])
        self._backward_fit_plot.setData([], [])
        if fit_results is None:
            return
        fit_result = fit_results.get(f'{self.x_channel_index}-{self.y_channel_index}', None)
        if fit_result is None:
            return
        separate = isinstance(fit_result, list)
        results = fit_result if separate else [fit_result]
        reports = []
        for direction, result in enumerate(results):
            if result is None:
                continue
            curve = (self.average_plot.fit_plot, self._backward_fit_plot)[direction]
            curve.setData(*result[1].high_res_best_fit)
            report = result[1].fit_report()
            reports.append(f'{"Forward" if direction == 0 else "Backward"}:\n{report}'
                           if separate else report)
        if reports:
            self.fit_pop = QtWidgets.QDialog()
            fit_pop_layout = QtWidgets.QVBoxLayout()
            self.fit_pop.setLayout(fit_pop_layout)
            fit_pop_text = QtWidgets.QTextEdit()
            fit_pop_text.setText('\n\n'.join(reports))
            fit_pop_text.setReadOnly(True)
            fit_pop_layout.addWidget(fit_pop_text)
            self.fit_pop.show()


    def update_image_data(self, raw_data, x_extent=None, y_label='Signal', y_unit='',
                          x_values=None):
        """
        Update only the 2-D image — suitable for per-data-point refreshes
        without recomputing the (more expensive) averaged signal plot.

        Parameters
        ----------
        raw_data : ndarray or None
            Shape ``(n_scans, n_points, n_channels)``.
        x_extent : (float, float) or None
            Fixed x-axis range.  Preferred over inferred range during scanning.
        y_label, y_unit : str
            Label / unit for the colour bar.
        x_values : ndarray or None
            See ``set_data``.
        """
        self._colorbar.set_label(text=y_label, unit=y_unit)
        self._update_image(raw_data, x_extent, x_values)

    def clear_data(self):
        """Clear both plots."""
        self.average_plot.data = None
        self._backward_curve.setData([], [])
        self._average_legend.clear()
        self._average_legend.setVisible(False)
        self.update_fit_curve(None)
        self._image_item.clear()
        self._mesh_item.setVisible(False)
        self._last_image_data = None
        self._last_x_extent = (0.0, 1.0)
        self._last_x_edges = None

    # ── Internal rendering ────────────────────────────────────────────────────

    @staticmethod
    def _nonuniform_x_edges(x_values, n_points):
        """
        Return the ``n_points + 1`` column edges for unevenly spaced, strictly
        increasing x positions, or None if the x positions are not usable or are
        evenly spaced (in which case a plain image is exact and faster).

        Each edge sits halfway between neighbouring points; the outer edges extend
        by the same half-spacing, matching ``DataImageItem.set_image_extent``.
        """
        if x_values is None:
            return None
        x = np.asarray(x_values, dtype=float)
        if x.ndim != 1 or x.size != n_points or n_points < 3 or not np.all(np.isfinite(x)):
            return None
        steps = np.diff(x)
        if not np.all(steps > 0):
            return None
        if np.allclose(steps, steps.mean(), rtol=1e-6, atol=0):
            return None
        mid = (x[:-1] + x[1:]) / 2
        return np.concatenate(([2 * x[0] - mid[0]], mid, [2 * x[-1] - mid[-1]]))

    def _update_image(self, raw_data, x_extent=None, x_values=None):
        """
        Shared image update logic used by both ``set_data`` and
        ``update_image_data``.

        The raw_data array has shape ``(n_scans, n_points, n_channels)``.
        We extract channel *yi*, transpose to ``(n_points, n_scans)`` so that
        pyqtgraph maps the first axis to x (the scan variable) and the second
        axis to y (scan line index), which is the physically meaningful layout.
        """
        # The 2-D image always uses column 0 (the independent / control variable)
        # as its x-axis, regardless of the average-plot x-channel selector.
        xi = 0
        yi = self.y_channel_index

        if (raw_data is not None
                and raw_data.ndim == 3
                and raw_data.shape[2] > max(xi, yi)):
            # Transpose: (n_scans, n_points) → (n_points, n_scans)
            # axis-0 → x (scan variable), axis-1 → y (scan line index)
            img = raw_data[:, :, yi].T.copy()

            # Determine x extent from caller hint or recorded x values
            if x_extent is not None:
                x_min, x_max = float(x_extent[0]), float(x_extent[1])
            else:
                all_x = raw_data[:, :, xi].ravel()
                finite_x = all_x[np.isfinite(all_x)]
                if finite_x.size > 1:
                    x_min, x_max = float(finite_x.min()), float(finite_x.max())
                elif finite_x.size == 1:
                    x_min, x_max = float(finite_x[0]), float(finite_x[0])
                else:
                    x_min, x_max = 0.0, float(img.shape[0])

            # Optional per-line normalisation.
            # After transpose, scan lines are columns (axis 1), so normalise
            # by the mean along axis 0 (across x points within each scan line).
            if self._normalize_checkbox.isChecked():
                try:
                    has_data = ~np.isnan(img).any(axis=0)  # use .all for live rescaling, .any if incomplete line not to be normalized.
                    if has_data.any():
                        global_mean = np.nanmean(img[:,has_data])
                        col_means = np.full(img.shape[1],global_mean)
                        col_means[has_data] = np.nanmean(img[:,has_data], axis=0)
                        col_means = col_means.reshape((1,col_means.shape[0]))
                        with np.errstate(invalid='ignore', divide='ignore'):
                            img = img * (global_mean / col_means)
                except Exception as e:
                    self.log.warning(f'Line normalize error: {e}')
                    self._normalize_checkbox.setChecked(False)

            self._last_image_data = img
            self._last_x_extent = (x_min, x_max)
            self._last_x_edges = self._nonuniform_x_edges(x_values, img.shape[0])
            self._render_image(img, x_min, x_max, self._last_x_edges)
        else:
            self._last_image_data = None
            self._last_x_extent = (0.0, 1.0)
            self._last_x_edges = None
            self._image_item.clear()
            self._mesh_item.setVisible(False)

    def _render_image(self, img, x_min, x_max, x_edges=None):
        if self._colorbar.mode is ColorBarWidget.ColorBarMode.PERCENTILE:
            self._image_item.set_image(image=img, autoLevels=False)
            levels = self._image_item.levels
            if levels is not None:
                self._colorbar.set_limits(*levels)
        else:
            self._image_item.set_image(
                image=img,
                autoLevels=False,
                levels=self._colorbar.limits,
            )
        if img is not None and img.shape[0] > 0 and img.shape[1] > 0:
            use_mesh = x_edges is not None
            self._image_item.setVisible(not use_mesh)
            self._mesh_item.setVisible(use_mesh)
            if use_mesh:
                # Scan lines sit at integers 1..n_scans, so their edges are at half-integers.
                y_edges = np.arange(img.shape[1] + 1) + 0.5
                x_grid, y_grid = np.meshgrid(x_edges, y_edges, indexing='ij')
                levels = self._image_item.levels
                if levels is not None:
                    self._mesh_item.setLevels(tuple(levels), update=False)
                self._mesh_item.setData(x_grid, y_grid, img, autoLevels=False)
            else:
                # After transpose: axis-0 = x (n_points), axis-1 = y (n_scans)
                # extent (1, n_scans) places pixel centres at integers 1..n_scans
                if img.shape[1] == 1:
                    x_low, x_high = sorted((x_min, x_max))
                    if x_low == x_high:
                        half_pixel = 0.5
                    elif img.shape[0] > 1:
                        half_pixel = (x_high - x_low) / (2 * (img.shape[0] - 1))
                    else:
                        half_pixel = 0
                    self._image_item.set_image_extent(
                        ((x_low - half_pixel, x_high + half_pixel), (0.5, 1.5)),
                        adjust_for_px_size=False,
                    )
                else:
                    self._image_item.set_image_extent(
                        ((x_min, x_max), (1, img.shape[1]))
                    )
            # Explicitly update the ViewBox x-range so both linked plots show
            # the correct span (setRect positions the image but does not move
            # the viewport automatically).
            self._image_widget.setXRange(x_min, x_max, padding=0.05)

    # ── Colorbar callbacks ────────────────────────────────────────────────────

    @QtCore.Slot(object)
    def _colorbar_mode_changed(self, mode):
        if self._colorbar.mode is ColorBarWidget.ColorBarMode.PERCENTILE:
            self._image_item.set_percentiles(self._colorbar.percentiles)
        else:
            self._image_item.set_percentiles(None)
        if self._last_image_data is not None:
            self._render_image(self._last_image_data, *self._last_x_extent, self._last_x_edges)

    @QtCore.Slot(tuple)
    def _colorbar_limits_changed(self, limits):
        lower, upper = limits
        if (self._colorbar.mode is not ColorBarWidget.ColorBarMode.PERCENTILE
                and self._last_image_data is not None):
            self._image_item.set_image(
                image=self._last_image_data,
                autoLevels=False,
                levels=(lower, upper),
            )
            self._mesh_item.setLevels((lower, upper))

    @QtCore.Slot(tuple)
    def _colorbar_percentiles_changed(self, percentiles):
        if (self._colorbar.mode is ColorBarWidget.ColorBarMode.PERCENTILE
                and self._last_image_data is not None):
            self._image_item.set_percentiles(percentiles)
            self._render_image(self._last_image_data, *self._last_x_extent, self._last_x_edges)
