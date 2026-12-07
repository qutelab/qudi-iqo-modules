# -*- coding: utf-8 -*-
"""Logic for manually controlling process setpoint outputs."""

from PySide6 import QtCore

from qudi.core.connector import Connector
from qudi.core.configoption import ConfigOption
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
        options:
            control_channels:  #If provided, which channels can be controlled by this logic.
                - ao1
    """

    _analog_out = Connector(name='analog_out', interface=ProcessSetpointInterface)
    _control_channels = ConfigOption(name='control_channels', default=[])

    sigValueChanged = QtCore.Signal(str, float)
    sigOperationFailed = QtCore.Signal(str)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._thread_lock = Mutex()
        self._last_state = {}

    def on_activate(self):
        if self._control_channels:
            verified_channels = []
            for channel in self._control_channels:
                if channel not in self.constraints.all_channels:
                    self.log.error(f'Configured channel {channel} not available')
                else:
                    verified_channels.append(channel)
            if len(verified_channels)>0:
                self._control_channels=verified_channels
        else:
            self._control_channels = list(self.constraints.all_channels)

        for channel in self._control_channels:
            self._last_state[channel] = self._analog_out().get_activity_state(channel)

    def on_deactivate(self):
        pass

    @property
    def constraints(self):
        """Constraints for the configured output channels."""
        return netobtain(self._analog_out().constraints)

    @QtCore.Slot(str, float)
    def set_value(self, channel, value):
        """Set a channel's setpoint, releasing the hardware afterwards only if not currently enabled."""
        with self._thread_lock:
            if channel not in self._control_channels:
                raise ValueError(f'Channel {channel} not configured')
            hardware = self._analog_out()
            try:
                try:
                    initial_state = hardware.get_activity_state(channel)
                    if not initial_state:
                        hardware.set_activity_state(channel, True)
                    hardware.set_setpoint(channel, value)
                finally:
                    if not initial_state:
                        hardware.set_activity_state(channel, False)
            except Exception as err:
                self.log.exception('Unable to set analog output "%s".', channel)
                self.sigOperationFailed.emit(f'Unable to set {channel}: {err}')
            else:
                self.sigValueChanged.emit(channel, float(value))

    @QtCore.Slot(str)
    def get_value(self, channel):
        """Read a channel's setpoint, releasing the hardware afterwards only if not currently enabled."""
        with self._thread_lock:
            if channel not in self._control_channels:
                raise ValueError(f'Channel {channel} not configured')
            hardware = self._analog_out()
            try:
                try:
                    initial_state = hardware.get_activity_state(channel)
                    if not initial_state:
                        hardware.set_activity_state(channel, True)
                    value = netobtain(hardware.get_setpoint(channel))
                finally:
                    if not initial_state:
                        hardware.set_activity_state(channel, False)
            except Exception as err:
                self.log.exception('Unable to get analog output "%s".', channel)
                self.sigOperationFailed.emit(f'Unable to get {channel}: {err}')
            else:
                self.sigValueChanged.emit(channel, float(value))

    @QtCore.Slot()
    def set_enable_channel(self,channel,state):
        '''
        Store the current state, then set the channel state. Use restore_enable_channel to revert to the setting prior to setting with this.
        '''
        if channel not in self._control_channels:
            raise ValueError(f'Channel {channel} not configured')
        hardware = self._analog_out()
        self._last_state[channel] = hardware.get_activity_state(channel)
        hardware.set_activity_state(channel,state)

    @QtCore.Slot()
    def restore_enable_channel(self,channel):
        '''
        Restore the channel state to what it was prior to being set with set_enable_channel.
        '''
        if channel not in self._control_channels:
            raise ValueError(f'Channel {channel} not configured')
        hardware = self._analog_out()
        hardware.set_activity_state(channel,self._last_state[channel])

