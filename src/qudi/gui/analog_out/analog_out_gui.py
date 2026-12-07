# -*- coding: utf-8 -*-
"""Simple GUI for manually controlling analog output setpoints."""

from PySide6 import QtCore, QtWidgets
from qudi.gui import gui_classes as gc

from qudi.core.connector import Connector
from qudi.core.module import GuiBase
from qudi.logic.analog_out_logic import AnalogOutLogic


class AnalogOutMainWindow(QtWidgets.QMainWindow):
    """Window containing one control row per output channel."""

    def __init__(self, constraints, configured_channels):
        super().__init__()
        self.setWindowTitle('qudi: Analog Output')
        widget = QtWidgets.QWidget()
        self.main_layout = QtWidgets.QGridLayout(widget)
        self.main_layout.setColumnStretch(1, 1)
        self.setCentralWidget(widget)
        self.value_spinboxes = {}
        self.set_buttons = {}
        self.get_buttons = {}

        units = constraints.channel_units
        limits = constraints.channel_limits
        for row, channel in enumerate(configured_channels):
            unit = units[channel]
            label = QtWidgets.QLabel(f'{channel} ({unit}):' if unit else f'{channel}:')
            value_spinbox = QtWidgets.QDoubleSpinBox()
            value_spinbox.setDecimals(4)
            value_spinbox.setRange(*limits[channel])
            value_spinbox.setSingleStep(0.0001)
            value_spinbox.setToolTip(f'Allowed range: {limits[channel]} {unit}'.strip())
            value_spinbox.setEnabled(False)
            set_button = gc.QPushButton('Set')
            set_button.setEnabled(False)
            get_button = gc.QPushButton('Get')
            self.main_layout.addWidget(label, row, 0)
            self.main_layout.addWidget(value_spinbox, row, 1)
            self.main_layout.addWidget(set_button, row, 2)
            self.main_layout.addWidget(get_button, row, 3)
            self.value_spinboxes[channel] = value_spinbox
            self.set_buttons[channel] = set_button
            self.get_buttons[channel] = get_button


class AnalogOutGui(GuiBase):
    """GUI for analog output setpoints.

    Example config:

    analog_out_gui:
        module.Class: 'analog_out.analog_out_gui.AnalogOutGui'
        connect:
            analog_out_logic: analog_out_logic
    """

    _analog_out_logic = Connector(name='analog_out_logic', interface=AnalogOutLogic)

    sigSetValue = QtCore.Signal(str, float)
    sigGetValue = QtCore.Signal(str)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._mw = None

    def on_activate(self):
        logic = self._analog_out_logic()
        self._mw = AnalogOutMainWindow(logic.constraints, logic._control_channels)
        self.sigSetValue.connect(logic.set_value, QtCore.Qt.ConnectionType.QueuedConnection)
        self.sigGetValue.connect(logic.get_value, QtCore.Qt.ConnectionType.QueuedConnection)
        logic.sigValueChanged.connect(self._value_changed, QtCore.Qt.ConnectionType.QueuedConnection)
        logic.sigOperationFailed.connect(self._operation_failed, QtCore.Qt.ConnectionType.QueuedConnection)

        for channel in self._mw.value_spinboxes:
            self._mw.set_buttons[channel].clicked.connect(
                lambda checked=False, ch=channel: self._set_clicked(ch)
            )
            self._mw.get_buttons[channel].clicked.connect(
                lambda checked=False, ch=channel: self.sigGetValue.emit(ch)
            )

        self._restore_window_geometry(self._mw)
        self.show()
        for channel in self._mw.value_spinboxes:
            self.sigGetValue.emit(channel)

    def on_deactivate(self):
        logic = self._analog_out_logic()
        self.sigSetValue.disconnect(logic.set_value)
        self.sigGetValue.disconnect(logic.get_value)
        logic.sigValueChanged.disconnect(self._value_changed)
        logic.sigOperationFailed.disconnect(self._operation_failed)
        self._save_window_geometry(self._mw)
        self._mw.close()
        self._mw = None

    def show(self):
        self._mw.show()
        self._mw.activateWindow()
        self._mw.raise_()

    def _set_clicked(self, channel):
        self.sigSetValue.emit(channel, self._mw.value_spinboxes[channel].value())

    @QtCore.Slot(str, float)
    def _value_changed(self, channel, value):
        if self._mw is not None:
            self._mw.value_spinboxes[channel].setValue(value)
            self._mw.value_spinboxes[channel].setEnabled(True)
            self._mw.set_buttons[channel].setEnabled(True)

    @QtCore.Slot(str)
    def _operation_failed(self, message):
        if self._mw is not None:
            QtWidgets.QMessageBox.warning(self._mw, 'Analog Output', message)