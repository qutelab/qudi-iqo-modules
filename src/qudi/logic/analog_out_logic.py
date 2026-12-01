# -*- coding: utf-8 -*-
"""Logic for manually controlling process setpoint outputs."""

from PySide6 import QtCore

from qudi.core.connector import Connector
from qudi.core.module import LogicBase
from qudi.interface.process_control_interface import ProcessSetpointInterface
from qudi.util.mutex import Mutex
from qudi.util.network import netobtain


class AnalogOutLogic(LogicBase):
    """Control individual analog outputs.

    Get returns the hardware setpoint, not a physical voltage measurement. Each
    operation activates and then deactivates the channel. With the NI hardware,
    activation writes the stored setpoint and ``keep_value: False`` resets the
    output to zero on deactivation.

    Example config:

    analog_out_logic:
        module.Class: 'analog_out_logic.AnalogOutLogic'
        connect:
            analog_out: nicard_63XX_ao
    """

    _analog_out = Connector(name='analog_out', interface=ProcessSetpointInterface)

    sigValueChanged = QtCore.Signal(str, float)
    sigOperationFailed = QtCore.Signal(str)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._thread_lock = Mutex()

    def on_activate(self):
        pass

    def on_deactivate(self):
        pass

    @property
    def constraints(self):
        """Constraints for the configured output channels."""
        return netobtain(self._analog_out().constraints)

    @QtCore.Slot(str, float)
    def set_value(self, channel, value):
        """Set a channel's setpoint, releasing the hardware afterwards."""
        with self._thread_lock:
            hardware = self._analog_out()
            try:
                try:
                    hardware.set_activity_state(channel, True)
                    hardware.set_setpoint(channel, value)
                finally:
                    hardware.set_activity_state(channel, False)
            except Exception as err:
                self.log.exception('Unable to set analog output "%s".', channel)
                self.sigOperationFailed.emit(f'Unable to set {channel}: {err}')

    @QtCore.Slot(str)
    def get_value(self, channel):
        """Read a channel's setpoint, releasing the hardware afterwards."""
        with self._thread_lock:
            hardware = self._analog_out()
            try:
                try:
                    hardware.set_activity_state(channel, True)
                    value = netobtain(hardware.get_setpoint(channel))
                finally:
                    hardware.set_activity_state(channel, False)
            except Exception as err:
                self.log.exception('Unable to get analog output "%s".', channel)
                self.sigOperationFailed.emit(f'Unable to get {channel}: {err}')
            else:
                self.sigValueChanged.emit(channel, float(value))