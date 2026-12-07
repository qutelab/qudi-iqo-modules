# -*- coding: utf-8 -*-

"""
This file contains a QDockWidget subclass for the laser control elements of the laser GUI.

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

__all__ = ('LaserControlDockWidget',)

from PySide6 import QtCore, QtWidgets
from qudi.gui import gui_classes as gc

from qudi.util.widgets.scientific_spinbox import ScienDSpinBox
from qudi.util.widgets.slider import DoubleSlider
from qudi.util.widgets.advanced_dockwidget import AdvancedDockWidget
from qudi.interface.simple_laser_interface import ControlMode


class LaserControlDockWidget(AdvancedDockWidget):
    """
    """
    sigControlModeChanged = QtCore.Signal(object)

    def set_power_groups_visible(self, power, current, percent):
        groups = (
            (self.power_group, power),
            (self.current_group, current),
            (self.percent_group, percent),
        )
        for group, visible in groups:
            group.setVisible(visible)

        layout = self.widget().layout()
        for group, _ in groups:
            layout.removeWidget(group)
        ordered_groups = (
            [group for group, visible in groups if visible]
            + [group for group, visible in groups if not visible]
        )
        for column, group in enumerate(ordered_groups):
            layout.addWidget(group, 3, column)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # generate main widget and layout
        main_widget = QtWidgets.QWidget()
        main_layout = QtWidgets.QGridLayout()
        main_layout.setContentsMargins(1, 1, 1, 1)
        main_widget.setLayout(main_layout)
        self.setWidget(main_widget)

        # generate child widgets
        # ToDo: Use toggle switches
        self.laser_button = gc.QPushButton('Laser')
        self.laser_button.setCheckable(True)
        main_layout.addWidget(self.laser_button, 0, 0)
        self.shutter_button = gc.QPushButton('Shutter')
        self.shutter_button.setCheckable(True)
        main_layout.addWidget(self.shutter_button, 0, 1)
        self.connect_button = gc.QPushButton('Connect')
        self.disconnect_button  = gc.QPushButton('Disconnect')
        main_layout.addWidget(self.connect_button,1,0)
        main_layout.addWidget(self.disconnect_button,1,1)

        group_box = QtWidgets.QGroupBox('Control Mode')
        layout = QtWidgets.QGridLayout()
        group_box.setLayout(layout)
        button_group = QtWidgets.QButtonGroup(self)
        self.control_power_radio_button = QtWidgets.QRadioButton('Constant Power')
        self.control_current_radio_button = QtWidgets.QRadioButton('Constant Current')
        self.control_powerMod_radio_button = QtWidgets.QRadioButton('Power Modulation')
        self.control_currentMod_radio_button = QtWidgets.QRadioButton('Current Modulation')
        self.control_percent_radio_button = QtWidgets.QRadioButton('Percent Power')
        button_group.addButton(self.control_power_radio_button)
        button_group.addButton(self.control_current_radio_button)
        button_group.addButton(self.control_powerMod_radio_button)
        button_group.addButton(self.control_currentMod_radio_button)
        button_group.addButton(self.control_percent_radio_button)
        layout.addWidget(self.control_power_radio_button,0,0)
        layout.addWidget(self.control_current_radio_button,0,1)
        layout.addWidget(self.control_powerMod_radio_button,1,0)
        layout.addWidget(self.control_currentMod_radio_button,1,1)
        layout.addWidget(self.control_percent_radio_button, 2, 0)
        self.control_power_radio_button.clicked.connect(
            lambda: self.sigControlModeChanged.emit(ControlMode.POWER)
        )
        self.control_current_radio_button.clicked.connect(
            lambda: self.sigControlModeChanged.emit(ControlMode.CURRENT)
        )
        self.control_powerMod_radio_button.clicked.connect(
            lambda: self.sigControlModeChanged.emit(ControlMode.POWER_MODULATION)
        )
        self.control_currentMod_radio_button.clicked.connect(
            lambda: self.sigControlModeChanged.emit(ControlMode.CURRENT_MODULATION)
        )
        self.control_percent_radio_button.clicked.connect(
            lambda: self.sigControlModeChanged.emit(ControlMode.PERCENT)
        )
        self.mode_buttons = {
            ControlMode.POWER: self.control_power_radio_button,
            ControlMode.CURRENT: self.control_current_radio_button,
            ControlMode.POWER_MODULATION: self.control_powerMod_radio_button,
            ControlMode.CURRENT_MODULATION: self.control_currentMod_radio_button,
            ControlMode.PERCENT: self.control_percent_radio_button,
        }
        main_layout.addWidget(group_box, 2, 0, 1, 2)

        group_box = QtWidgets.QGroupBox('Power')
        self.power_group = group_box
        layout = QtWidgets.QVBoxLayout()
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        group_box.setLayout(layout)
        self.power_spinbox = ScienDSpinBox()
        self.power_spinbox.setDecimals(2)
        self.power_spinbox.setMinimum(-1)
        self.power_spinbox.setSuffix('W')
        self.power_spinbox.setMinimumWidth(75)
        self.power_spinbox.setReadOnly(True)
        self.power_spinbox.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.power_spinbox.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.power_spinbox.setMouseTracking(False)
        self.power_spinbox.setKeyboardTracking(False)
        layout.addWidget(self.power_spinbox)
        self.power_setpoint_spinbox = ScienDSpinBox()
        self.power_setpoint_spinbox.setDecimals(2)
        self.power_setpoint_spinbox.setMinimum(0)
        self.power_setpoint_spinbox.setSuffix('W')
        self.power_setpoint_spinbox.setMinimumWidth(75)
        layout.addWidget(self.power_setpoint_spinbox)
        self.power_slider = DoubleSlider(QtCore.Qt.Orientation.Vertical)
        self.power_slider.set_granularity(10000)  # 0.01% precision
        self.power_slider.setMinimumHeight(200)
        self.power_slider.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred,
                                        QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self.power_slider)
        main_layout.addWidget(group_box, 3, 0)

        group_box = QtWidgets.QGroupBox('Current')
        self.current_group = group_box
        layout = QtWidgets.QVBoxLayout()
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        group_box.setLayout(layout)
        self.current_spinbox = ScienDSpinBox()
        self.current_spinbox.setDecimals(2)
        self.current_spinbox.setMinimum(-1)
        self.current_spinbox.setMinimumWidth(75)
        self.current_spinbox.setReadOnly(True)
        self.current_spinbox.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.current_spinbox.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.current_spinbox.setMouseTracking(False)
        self.current_spinbox.setKeyboardTracking(False)
        layout.addWidget(self.current_spinbox)
        self.current_setpoint_spinbox = ScienDSpinBox()
        self.current_setpoint_spinbox.setDecimals(2)
        self.current_setpoint_spinbox.setMinimum(0)
        self.current_setpoint_spinbox.setMinimumWidth(75)
        layout.addWidget(self.current_setpoint_spinbox)
        self.current_slider = DoubleSlider(QtCore.Qt.Orientation.Vertical)
        self.current_slider.set_granularity(10000)  # 0.01% precision
        self.current_slider.setRange(0, 100)
        self.current_slider.setMinimumHeight(200)
        self.current_slider.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred,
                                          QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self.current_slider)
        main_layout.addWidget(group_box, 3, 1)

        self.percent_group = QtWidgets.QGroupBox('Percent Power')
        layout = QtWidgets.QVBoxLayout(self.percent_group)
        self.percent_spinbox = ScienDSpinBox()
        self.percent_spinbox.setRange(0, 100)
        self.percent_spinbox.setSuffix('%')
        self.percent_spinbox.setReadOnly(True)
        self.percent_spinbox.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.percent_setpoint_spinbox = ScienDSpinBox()
        self.percent_setpoint_spinbox.setRange(0, 100)
        self.percent_setpoint_spinbox.setSuffix('%')
        self.percent_slider = DoubleSlider(QtCore.Qt.Orientation.Vertical)
        self.percent_slider.set_granularity(10000)
        self.percent_slider.setRange(0, 100)
        self.percent_slider.setMinimumHeight(200)
        layout.addWidget(self.percent_spinbox)
        layout.addWidget(self.percent_setpoint_spinbox)
        layout.addWidget(self.percent_slider)
        main_layout.addWidget(self.percent_group, 3, 2)

        self.piezo_group = QtWidgets.QGroupBox('Piezo')
        layout = QtWidgets.QHBoxLayout(self.piezo_group)
        self.piezo_button = gc.QPushButton('Enable')
        self.piezo_button.setCheckable(True)
        self.piezo_voltage_spinbox = ScienDSpinBox()
        self.piezo_voltage_spinbox.setSuffix('V')
        layout.addWidget(self.piezo_button)
        layout.addWidget(self.piezo_voltage_spinbox)
        main_layout.addWidget(self.piezo_group, 4, 0, 1, 3)
        main_widget.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Expanding)
