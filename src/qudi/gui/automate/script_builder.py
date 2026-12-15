import sys
import os
import json
import time
from turtle import position
import numpy as np

from qudi.core.module import GuiBase
from qudi.core.connector import Connector
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QListWidget,
    QHBoxLayout, QDialog, QLabel, QFileDialog, QMessageBox,
    QCheckBox, QFormLayout, QSpinBox, QDoubleSpinBox, QProgressBar, QMainWindow
)
from PySide6 import QtWidgets as qw
from PySide6 import QtCore
from PySide6.QtCore import Qt
from qudi.gui import gui_classes as gc

from qudi.util.mutex import RecursiveMutex, Mutex
from qudi.core.configoption import ConfigOption
from qudi.util.widgets.scientific_spinbox import ScienDSpinBox

import importlib
import qudi.gui.automate.grid_maker as grid_maker

from time import sleep

# ###
# Example config, make sure to extend as new connectors are added:
# 	script_builder:
# 			module.Class: automate.script_builder.ScriptBuilderGUI
# 		options:
#           has_picoharp : True  #If picoharp with snapi is installed and available
#           picoharp_deviceini : "C:\Users\bng\qudi-beta\qudi-iqo-modules\src\qudi\gui\automate\custom\PH330_Edge.ini"

## To add new functions: Populate the entry in FunctionCatalog, including the register decorator and finish functions
##  then ensure that the required logic is loaded in the ScriptBuilderGUI _logic_dict
##  or connect a custom script as seen for the picoharp.


# ---------------------- FUNCTION CATALOG ----------------------
class FunctionCatalog(QtCore.QObject):
    sigFuncComplete = QtCore.Signal(str)  #Emits log string when function completes, can be connected to log_result in ScriptBuilderGUI
    sigInterrupt = QtCore.Signal()  #This should only be used internally as it's globally disconnected regularly.

    def __init__(self, parent):  #Parent required to access logic modules
        super().__init__(parent)
        self.parent = parent
        self.log=self.parent.log
        
        self.folder_path = None
        self._func_running = False
        self._finish_lock = Mutex()
        self.sigFuncComplete.connect(lambda _: setattr(self,'_func_running',False))

    def finish(self,interrupt=False):  #Call interrupt, disconnect all signals then reinitialize.
        if interrupt:
            self.sigInterrupt.emit()
        sleep(0.1)
        self._func_running=False

    def _discover_functions(self):
        for name, connector in self.parent._connectors.items():
            setattr(self, name, connector)
        for name, custom in self.parent._custom.items():
            setattr(self,name,custom)
        funcs = {}
        for attr_name in dir(self):
            if attr_name.startswith("_"):
                continue
            attr = getattr(self, attr_name)
            if callable(attr) and hasattr(attr, "_meta"):
                if not attr._meta.get("hidden", False):
                    depend_failed=False
                    for dep in attr._meta['dep']:
                        if dep is None:
                            continue
                        if getattr(self,dep,None) is None:
                            self.log.info(f'Dependency {dep} not available, cannot load {attr_name}.')
                            depend_failed=True
                            break
                    if not depend_failed:
                        funcs[attr_name] = attr
        self._functions = funcs

    def list_functions(self):
        return list(self._functions.keys())

    def get_meta(self, func_name):
        return self._functions[func_name]._meta

    def call(self, func_entry, coord_label=None):
        if self._func_running:  #This shouldn't happen, but just in case prevent to functions running simultaneously
            return
        self._func_running=True
        func_name = func_entry["name"]
        func = self._functions[func_name]
        meta = func._meta
        
        start_position = [self.scanning_logic().scanner_position[coord] for coord in ['x','y','z']]
        self._metadata = {"SB_start_position": start_position}  #Reset each call, will be passed to save functions
        if coord_label is not None: self._metadata["SB_coord_label"] = coord_label  #For logging grid coordinate, can be used in functions by accessing self._metadata

        if "params" in func_entry:
            kwargs = func_entry["params"]
            typed_kwargs = {}
            for k, spec in meta["params"].items():
                default = spec.get("default")
                if callable(default):
                    default = default(self)
                val = kwargs.get(k, default)  #Use provided value if available, otherwise default
                if type(spec["type"]) is list: #
                    typed_kwargs[k] = spec["type"][0](val)
                else:
                    typed_kwargs[k] = spec["type"](val)  #Cast to correct type
            self._metadata.update({f'SB_{key}':value for key,value in typed_kwargs.items()})
            res = func(**typed_kwargs)
        else:
            res = func()
        return res


    @staticmethod
    def register(params: dict = {}, dep=None, returns="log", hidden=False):
        def decorator(func):
            func._meta = {
                "params": params,
                "dep":dep if type(dep) is list else [dep],
                "returns": returns,
                "hidden": hidden,
            }
            return func
        return decorator

    @property
    def metadata(self):
        if hasattr(self,'_metadata'):
            return self._metadata
        else:
            return {}
    
    ##############################################################################################################
    ### Function definitions below. Use @register({param dict} , dep=name of Required Module(s), returns=Optional)  
    ### then def function():
    ### If no input parameters, still use @register()
    ### Emits string will save that string to log.
    ### Using lambda ctx in default will pull currently set values when the dialog opens, ctx is the context.
    ### Implemented types: float (DoubleSpinBox), int (SpinBox), bool (Checkbox), list(ComboBox)
    ### For lists, "type" is defined as [type], i.e. a list containing the type that will be populated in the list.
    ###  then "entries" is required for the possible choices.
    ##############################################################################################################


    @register(dep='optimize_logic')
    def optimize(self):
        self._start_position = [self.scanning_logic().scanner_position[coord] for coord in ['x','y','z']]
        self.optimize_logic().start_optimize()
        self.optimize_logic().sigOptimizeStateChanged.connect(self.finish_optimize, Qt.QueuedConnection)
        self.sigInterrupt.connect(lambda : self.finish_optimize(interrupted=True), Qt.QueuedConnection)
        
    def finish_optimize(self,state=None, pos=None, fit=None, interrupted=False):  #Slot needs to receive all objects from signal.
        with self._finish_lock:
            if self.optimize_logic().optimizer_running and not interrupted:
                return  #Optimizer emits at end of each stage, only catch when complete.
            if fit and state:
                scanResult = True
            else:  # There's no way to fully distinguish when a optimize is complete vs independently interrupted as the complete emits two signals, the second which matches interrupted.
                scanResult = False
            if not scanResult and interrupted is False:  # Irrelevant call, ignore.
                return
            try:
                self.optimize_logic().sigOptimizeStateChanged.disconnect(self.finish_optimize)
                self.sigInterrupt.disconnect()
            except:
                pass 
            if interrupted:
                self.optimize_logic().stop_optimize()
                return
            final_position = [self.scanning_logic().scanner_position[coord] for coord in ['x','y','z']]
            self.sigFuncComplete.emit(f"Optimized from {self._start_position} to {final_position}")

    @register(dep='simple_scan_logic', params={'duration_s': {"type": float, "default": lambda ctx: 1}})  #Borrow simple_scan_logic data_scanner to get a single value from all configured inputs
    def get_inputs_value(self, duration_s):
        scanner = self.simple_scan_logic()._data_scanner()
        if duration_s >0.01:  #DAQ has min rate of 1 Hz, so collect multiple and average.
            scanner.set_sample_rate(100/duration_s)
            scanner.set_frame_size(100)
            result = scanner.acquire_frame(frame_size=100)
            result = {key:[np.mean(values)] for key,values in result.items()}
        else:
            scanner.set_sample_rate(1/duration_s)
            scanner.set_frame_size(1)
            result = scanner.acquire_frame(frame_size=1)
        
        resultStr = 'Scanner values:\n' + '\n'.join([f'   {channel} : {values[0]}' for channel,values in result.items()])

        self.sigFuncComplete.emit(resultStr)


    @register(dep='spectrometer_logic', params={
        "center_wavelength": {"type": float, "default": lambda ctx: ctx.spectrometer_logic().wavelength},
        "exposure_time": {"type": float, "default": lambda ctx: ctx.spectrometer_logic().exposure_time},
        "number_spectra": {"type": int, "default": lambda ctx: ctx.spectrometer_logic().number_spectra},
        "data_type": {"type":[str], "entries": ['spectrum','background'], "default": 'spectrum'},
    })
    def record_spectrum(self, center_wavelength, exposure_time, number_spectra, data_type):
        # Implementation for recording spectrum
        self.spectrometer_logic().wavelength = center_wavelength
        self.spectrometer_logic().exposure_time = exposure_time
        self.spectrometer_logic().background_correction = False #For consistency
        if data_type=='spectrum':
            self.spectrometer_logic().number_spectra = number_spectra
            self.spectrometer_logic().run_acquire_spectrum()
        elif data_type=='background':
            self.spectrometer_logic().number_background = number_spectra
            self.spectrometer_logic().run_acquire_background()
        self.spectrometer_logic().sig_acquisition_complete.connect(self.finish_record_spectrum, Qt.QueuedConnection)
        self.sigInterrupt.connect(lambda : self.finish_record_spectrum(interrupted=True), Qt.QueuedConnection)
    
    def finish_record_spectrum(self,data_type=None, interrupted=False): 
        #if (self.spectrometer_logic().acquisition_running):
        #    return  # State update signals will be emitted before finished.
        with self._finish_lock:
            try:
                self.spectrometer_logic().sig_acquisition_complete.disconnect(self.finish_record_spectrum)
                self.sigInterrupt.disconnect()
            except: 
                pass
            if interrupted:
                self.spectrometer_logic().stop()
                return
            if data_type=='spectrum':
                filepath = self.spectrometer_logic().save_spectrum_data(root_dir=self.folder_path,metadata=self.metadata)
            elif data_type=='background':
                filepath = self.spectrometer_logic().save_spectrum_data(background=True,root_dir=self.folder_path,metadata=self.metadata)
            self.sigFuncComplete.emit(f"Recorded {self.spectrometer_logic().number_spectra} {data_type} "
                                    f"at {self.spectrometer_logic().wavelength} nm "
                                    f"with {self.spectrometer_logic().exposure_time} s exposure time. Data saved to {filepath}")

    @register(dep='simple_scan_logic', params={
        "x_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[0]}, 
        "x_end": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[1]},
        "number_steps": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().x_range[2]},
        "time_per": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_per},
        "time_wait": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait},
        "time_wait_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait_start},
        "number_scans": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().number_scans},
        "scan_order": {"type":[str], "entries": lambda ctx: ctx.simple_scan_logic()._scan_order_options,
                        "default": lambda ctx: ctx.simple_scan_logic()._scan_order},
        "RF_power": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().odmrScanner._static_set_parameters['RF Power'][1]},
    })
    def record_ODMR(self, x_start, x_end, number_steps, time_per, time_wait, time_wait_start, number_scans, scan_order, RF_power):
        # Implementation of simple scan specifically using ODMR to control its specific parameters.
        self.simple_scan_logic().scan_device = 'ODMR'
        self.simple_scan_logic().x_range = (x_start,x_end,number_steps)
        self.simple_scan_logic().time_per = time_per
        self.simple_scan_logic().time_wait = time_wait
        self.simple_scan_logic().time_wait_start = time_wait_start
        self.simple_scan_logic().number_scans = number_scans
        self.simple_scan_logic().scan_order = scan_order
        self.simple_scan_logic().set_static_set_parameter_value('ODMR','RF Power', RF_power)
        
        self.simple_scan_logic().start_scan()
        self.simple_scan_logic().sigScanComplete.connect(self.finish_record_scan, Qt.QueuedConnection) #Same process for ending
        self.sigInterrupt.connect(lambda : self.finish_record_scan(interrupted=True), Qt.QueuedConnection)  

    @register(dep='simple_scan_logic', params={
        "x_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[0]}, 
        "x_end": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[1]},
        "number_steps": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().x_range[2]},
        "time_per": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_per},
        "time_wait": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait},
        "time_wait_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait_start},
        "number_scans": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().number_scans},
        "scan_order": {"type":[str], "entries": lambda ctx: ctx.simple_scan_logic()._scan_order_options,
                        "default": lambda ctx: ctx.simple_scan_logic()._scan_order},
        "RF_power": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().pulsedOdmrScanner._static_set_parameters['RF Power'][1]},
    })
    def record_Pulsed_ODMR(self, x_start, x_end, number_steps, time_per, time_wait, time_wait_start, number_scans, scan_order, RF_power):
        # Implementation of simple scan specifically using Pulsed ODMR to control its specific parameters.
        self.simple_scan_logic().scan_device = 'Pulsed ODMR'
        self.simple_scan_logic().x_range = (x_start,x_end,number_steps)
        self.simple_scan_logic().time_per = time_per
        self.simple_scan_logic().time_wait = time_wait
        self.simple_scan_logic().time_wait_start = time_wait_start
        self.simple_scan_logic().number_scans = number_scans
        self.simple_scan_logic().scan_order = scan_order
        self.simple_scan_logic().set_static_set_parameter_value('Pulsed ODMR','RF Power', RF_power)
        
        self.simple_scan_logic().start_scan()
        self.simple_scan_logic().sigScanComplete.connect(self.finish_record_scan, Qt.QueuedConnection) #Same process for ending
        self.sigInterrupt.connect(lambda : self.finish_record_scan(interrupted=True), Qt.QueuedConnection)  
  
    @register(dep='simple_scan_logic', params={
        "t_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[0]}, 
        "t_end": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[1]},
        "number_steps": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().x_range[2]},
        "time_per": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_per},
        "time_wait": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait},
        "time_wait_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait_start},
        "number_scans": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().number_scans},
        "scan_order": {"type":[str], "entries": lambda ctx: ctx.simple_scan_logic()._scan_order_options,
                        "default": lambda ctx: ctx.simple_scan_logic()._scan_order},
        "RF_power": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().timedOdmrScanner._static_set_parameters['RF Power'][1]},
        "Frequency": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().timedOdmrScanner._static_set_parameters['Frequency'][1]},
    })
    def record_Timed_ODMR(self, t_start, t_end, number_steps, time_per, time_wait, time_wait_start, number_scans, scan_order, RF_power, Frequency):
        # Implementation of simple scan specifically using Pulsed ODMR to control its specific parameters.
        self.simple_scan_logic().scan_device = 'Timed ODMR'
        self.simple_scan_logic().x_range = (t_start,t_end,number_steps)
        self.simple_scan_logic().time_per = time_per
        self.simple_scan_logic().time_wait = time_wait
        self.simple_scan_logic().time_wait_start = time_wait_start
        self.simple_scan_logic().number_scans = number_scans
        self.simple_scan_logic().scan_order = scan_order
        self.simple_scan_logic().set_static_set_parameter_value('Timed ODMR','RF Power', RF_power)
        self.simple_scan_logic().set_static_set_parameter_value('Timed ODMR','Frequency', Frequency)
        
        self.simple_scan_logic().start_scan()
        self.simple_scan_logic().sigScanComplete.connect(self.finish_record_scan, Qt.QueuedConnection) #Same process for ending
        self.sigInterrupt.connect(lambda : self.finish_record_scan(interrupted=True), Qt.QueuedConnection)    
    
    @register(dep='simple_scan_logic', params={
        "scan_device": {"type": [str], "entries": lambda ctx: ctx.simple_scan_logic().device_dict, 
                        "default": lambda ctx: list(ctx.simple_scan_logic().device_dict.keys())[0]},  #For listable, set values as source list.
        "x_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[0]}, 
        "x_end": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().x_range[1]},
        "number_steps": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().x_range[2]},
        "time_per": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_per},
        "time_wait": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait},
        "time_wait_start": {"type": float, "default": lambda ctx: ctx.simple_scan_logic().time_wait_start},
        "number_scans": {"type": int, "default": lambda ctx: ctx.simple_scan_logic().number_scans},
        "scan_order": {"type":[str], "entries": lambda ctx: ctx.simple_scan_logic()._scan_order_options,
                        "default": lambda ctx: ctx.simple_scan_logic()._scan_order},
    })
    def record_scan(self, scan_device, x_start, x_end, number_steps, time_per, time_wait, time_wait_start, number_scans, scan_order):
        # Implementation for recording generic scan. Logic will contain list of addressable devices.
        self.simple_scan_logic().scan_device = scan_device
        self.simple_scan_logic().x_range = (x_start,x_end,number_steps)
        self.simple_scan_logic().time_per = time_per
        self.simple_scan_logic().time_wait = time_wait
        self.simple_scan_logic().time_wait_start = time_wait_start
        self.simple_scan_logic().number_scans = number_scans
        self.simple_scan_logic().scan_order = scan_order
        
        self.simple_scan_logic().start_scan()
        self.simple_scan_logic().sigScanComplete.connect(self.finish_record_scan, Qt.QueuedConnection)
        self.sigInterrupt.connect(lambda : self.finish_record_scan(interrupted=True), Qt.QueuedConnection)

    def finish_record_scan(self, scan_success=False, interrupted=False):
        with self._finish_lock:
            try:
                self.simple_scan_logic().sigScanComplete.disconnect(self.finish_record_scan)
                self.sigInterrupt.disconnect()
            except: 
                pass
            if interrupted:
                self.simple_scan_logic().stop_scan()
                return
            if scan_success:
                filepath = self.simple_scan_logic().save_data(root_dir=self.folder_path, metadata=self.metadata)
                self.sigFuncComplete.emit(f"Done scan: {self.simple_scan_logic().x_range}. Data saved to {filepath}")
            else:
                self.sigFuncComplete.emit(f"Scan failed")

    @register(dep='positioner_logic', params={
        "axis": {"type": [str], "entries": lambda ctx: ctx.positioner_logic().axis_names}, #"default": lambda ctx: ctx.positioner_logic().axis_names[0]
        "direction": {"type": [str], "entries": ['Up','Down']} ,
        "number_steps": {"type": int, "default": 0},
        "frequency": {"type": int, "default": 25},
        "step_voltage": {"type": float, "default": 25},
        "offset_voltage":{"type": float, "default": 0},
    })
    def positioner(self, axis,direction,number_steps,frequency,step_voltage,offset_voltage):
        self.positioner_logic().set_offset_voltage(axis, offset_voltage)
        if number_steps>0:
            self.positioner_logic().sigActivityChanged.connect(self.finish_positioner, Qt.QueuedConnection)
            self.sigInterrupt.connect(lambda : self.finish_positioner(interrupted=True), Qt.QueuedConnection) 
            self.positioner_logic().set_step_voltage(axis,step_voltage)
            self.positioner_logic().set_step_freq(axis,frequency)
            if direction=='Up':
                self.positioner_logic().step_up(axis,number_steps)
            else:
                self.positioner_logic().step_down(axis,number_steps)
        else:
            self.finish_positioner()

    def finish_positioner(self, axis=None, state=None, interrupted=False):
        with self._finish_lock:
            if state:
                return  #Move not complete
            try:
                self.sigInterrupt.disconnect()
                self.positioner_logic().sigActivityChanged.disconnect(self.finish_positioner)
            except: 
                pass
            if interrupted:
                self.positioner_logic().stop()
                return
            self.sigFuncComplete.emit(f"Done positioner")
            

    
    @register(dep='picoharp', params={
        "acquisition_time_ms": {"type": int, "default": lambda ctx: 30000},
        "binning_2pN": {"type": int, "default": lambda ctx: 8},
        "save_ptu": {"type": bool, "default": lambda ctx: False},
    })
    def pico_measure_lifetime(self, acquisition_time_ms,binning_2pN, save_ptu):
        # Implementation for recording spectrum
        self.picoharp.sigWorkerFinished.connect(self.finish_measure_lifetime, Qt.QueuedConnection)
        self.sigInterrupt.connect(lambda : self.picoharp.sigInterrupt.emit())
        if save_ptu:
            root_dir = self.folder_path
        else:
            root_dir = None
        self.picoharp.sigAcquireLifetime.emit(acquisition_time_ms, binning_2pN, root_dir)
        #self.sigInterrupt.connect(self.spectrometer_logic().stop)  # Tell interrupt signal how to stop function

    def finish_measure_lifetime(self,error):
        if not self._func_running:
            return  # State update signals will be emitted before finished.
        self._func_running = False
        # print('Finish spectrum')
        self.sigInterrupt.disconnect()
        self.picoharp.sigWorkerFinished.disconnect()
        if error is not None:
            self.log.error(f'Error during lifetime measurement: {error}')
            return

        filepath = self.picoharp.save_data(root_dir=self.folder_path, metadata=self.metadata)
        self.sigFuncComplete.emit(f"Recorded lifetime. Data saved to {filepath}")
        
    @register(dep='picoharp', params={
        "acquisition_time_ms": {"type": int, "default": lambda ctx: 10000},
        "windowsize_ps": {"type": int, "default": lambda ctx: 100000},
        "binsize_ps": {"type": int, "default": lambda ctx: 256},
        "save_ptu": {"type": bool, "default": lambda ctx: False},
    })
    def pico_measure_G2(self, acquisition_time_ms, windowsize_ps, binsize_ps, save_ptu):
        # Implementation for recording spectrum

        self.picoharp.sigWorkerFinished.connect(self.finish_measure_G2, Qt.QueuedConnection)
        self.sigInterrupt.connect(lambda : self.picoharp.sigInterrupt.emit())
        if save_ptu:
            root_dir = self.folder_path
        else:
            root_dir = None

        self.picoharp.sigAcquireG2.emit(acquisition_time_ms, windowsize_ps, binsize_ps, root_dir)
        #self.sigInterrupt.connect(self.spectrometer_logic().stop)  # Tell interrupt signal how to stop function

    def finish_measure_G2(self,error):
        if not self._func_running:
            return  # State update signals will be emitted before finished.
        self._func_running = False
        # print('Finish spectrum')
        self.sigInterrupt.disconnect()
        self.picoharp.sigWorkerFinished.disconnect()
        if error is not None:
            self.log.error(f'Error during lifetime measurement: {error}')
            return

        filepath = self.picoharp.save_g2_data(root_dir=self.folder_path, metadata=self.metadata)
        self.sigFuncComplete.emit(f"Recorded G2. Data saved to {filepath}")

    @register(dep='picoharp', )
    def pico_count_rate(self):
        self.picoharp.save_count_rate(root_dir=self.folder_path, metadata=self.metadata)
        self.sigFuncComplete.emit(f"Recorded pico count rate")


    @register(dep='analog_out_logic',params={
        "channel": {"type": [str], "entries": lambda ctx: ctx.analog_out_logic()._control_channels},
        "setpoint": {"type": float, "default": lambda ctx: 0}
        })
    def set_analog_out(self,channel, setpoint):
        self.analog_out_logic().set_value(channel, setpoint)
        self.sigFuncComplete.emit(f'Analog output channel {channel} set to {setpoint}')



    _loop_list = []  #Allow for nested loops
    @register(params={"loop_count": {"type": int, "default": 1}})
    def LOOP_START(self, loop_count):
        self._loop_list.append( (loop_count, 0, self.parent._mw._current_script_idx) )
        self.parent._mw.loop_progress.setMaximum(loop_count)
        self.parent._mw.loop_progress.setValue(1)
        self.sigFuncComplete.emit(f"Starting loop of {loop_count} iterations")

    @register()
    def LOOP_END(self):
        loop = self._loop_list[-1]
        if loop[1] < loop[0]-1:  #If we haven't reached the end of the loop, jump back to start
            self.parent._mw._current_script_idx = loop[2]  #Jump back to the function after loop_start
            self._loop_list[-1] = (loop[0], loop[1]+1, loop[2])  #Update loop count
            self.parent._mw.loop_progress.setValue(loop[1]+2)
            self.sigFuncComplete.emit(f"Loop iteration {loop[1]+2} of {loop[0]}")
        else:  #Otherwise, we're done with the loop, pop it from the list and continue
            self._loop_list.pop()
            if self._loop_list:  #Restore the enclosing loop's display
                parent_loop = self._loop_list[-1]
                self.parent._mw.loop_progress.setMaximum(parent_loop[0])
                self.parent._mw.loop_progress.setValue(parent_loop[1]+1)
            else:
                self.parent._mw.loop_progress.reset()
            self.sigFuncComplete.emit(f"Finished loop of {loop[0]} iterations")

    _grid_break_start = 0
    @register()
    def GRID_BREAK(self):
        #Handled by loop logic
        self.sigFuncComplete.emit('')

    _delay_active=False
    @register(params={"delay_time": {"type": float, "default": 1}})
    def DELAY(self, delay_time):
        if delay_time>0:
            self._delay_active=True
            self.sigInterrupt.connect(lambda: self.finish_delay(True))
            QtCore.QTimer.singleShot(int(delay_time*1000), lambda: self.finish_delay(False))

    def finish_delay(self, interrupted=True):
        if not self._delay_active:
            return

        self._delay_active=False
        self.sigInterrupt.disconnect()
        if interrupted:
            self.sigFuncComplete.emit('Delay interrupted')
        else:
            self.sigFuncComplete.emit('Delay complete')






    ### TODO: scanner_gui, x,y, and/or z scans
        

# ---------------------- PARAMETER DIALOG ----------------------
class ParamDialog(QDialog):
    def __init__(self, ctx, func_name, meta, values={}):
        super().__init__()
        self.setWindowTitle(func_name)
        self.inputs = {}

        layout = QFormLayout()

        for name, spec in meta["params"].items():
            if type(spec['type']) == list:
                entries = spec.get("entries")
                if callable(entries):
                    entries = entries(ctx)
                widget = qw.QComboBox()
                widget.addItems(entries)

                default = spec.get("default")
                if callable(default):
                    default = default(ctx)
                val = values.get(name, default)
                widget.setCurrentText(val)

            elif spec['type'] == bool:
                default = spec.get("default")
                if callable(default):
                    default = default(ctx)
                val = values.get(name, default)
                widget = qw.QCheckBox()
                widget.setChecked(val)


            else:
                default = spec.get("default")
                if callable(default):
                    default = default(ctx)
                val = values.get(name, default)  #Use provided value if available, otherwise default
                if spec['type'] == int:
                    widget = QSpinBox()
                    widget.setMaximum(99999999)  #SpinBoxes typically max at 99
                    widget.setValue(val)
                else:
                    widget = ScienDSpinBox()
                    widget.setDecimals(9)
                    widget.setValue(val)
            widget.setMinimumWidth(200)

            layout.addRow(QLabel(name), widget)
            self.inputs[name] = widget

        ok_btn = gc.QPushButton("OK")
        ok_btn.clicked.connect(self.accept)
        layout.addRow(ok_btn)
        self.setLayout(layout)

    def get_values(self):
        res = {}
        for name,widget in self.inputs.items():
            if type(widget)==qw.QComboBox:
                res[name] = widget.currentText()
            elif type(widget)==qw.QCheckBox:
                res[name] = widget.isChecked()
            else:
                res[name] = widget.value()
        return res
from time import sleep
# ---------------------- MAIN GUI ----------------------
class ScriptBuilderGUI(GuiBase):
    _has_picoharp = ConfigOption(name='has_picoharp', default=False)
    _picoharp_deviceini = ConfigOption(name='picoharp_deviceini', default='')

    # These will be handled manually, not in config.
    _logic_dict = {  # var_name: (logic_module, interface)
        'optimize_logic': ('scanning_optimize_logic', 'ScanningOptimizeLogic'),
        'scanning_logic': ('scanning_probe_logic', 'ScanningProbeLogic'),
        'scanning_data_logic': ('scanning_data_logic', 'ScanningDataLogic'),
        'spectrometer_logic': ('spectrometer_logic', 'SpectrometerLogic'),
        'simple_scan_logic': ('simple_scan_logic', 'SimpleScanLogic'),
        'positioner_logic': ('positioner_logic', 'PositionerLogic'),
        'analog_out_logic': ('analog_out_logic', 'AnalogOutLogic'),
    }
    for var_name, (logic_module,interface) in _logic_dict.items():
        locals()[var_name] = Connector(interface=interface,optional=True)
    
        
    #spectrometer_logic = Connector(interface=SpectrometerLogic, optional=True)
    #simple_scan_logic = Connector(interface=SimpleScanLogic, optional=True)
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        importlib.reload(grid_maker)


    def on_activate(self):
        self._functionCatalog = FunctionCatalog(self)
        self._grid_maker = grid_maker.GridApp(self)
        self._mw = ScriptBuilder(self)
        
        self._connectors = {}
        self._custom = {}
        module_manager = self._qudi_main.module_manager
        for var_name, (logic_module, interface) in self._logic_dict.items():
            if logic_module not in module_manager:
                self.log.warning(f'Module {logic_module} not found')
                self._connectors[var_name]=None
            else:
                try:
                    if not module_manager[logic_module].is_active:
                        module_manager.activate_module(logic_module)
                    getattr(self,var_name).connect(module_manager[logic_module].instance)
                    self._connectors[var_name]=getattr(self,var_name)
                except Exception as e:
                    self.log.warning(f'Error loading module {logic_module}:\n{e}')
                    self._connectors[var_name]=None

            if var_name == 'scanning_logic' and self._connectors[var_name] is None:
                raise RuntimeError(f'Failed to load, script builder requires {logic_module}.')

        #Custom connections:
        if self._has_picoharp:
            try:
                from qudi.gui.automate.custom import pico_snapi
                import importlib
                importlib.reload(pico_snapi)
                self._custom['picoharp'] = pico_snapi.Picoharp(deviceini=self._picoharp_deviceini)
                if not self._custom['picoharp']._running:
                    self._custom['picoharp'].startup()
            except Exception as e:
                self.log.warning(f'Error loading picoharp: {e}')
                self._custom['picoharp'] = None
        else:
            self._custom['picoharp'] = None

        self._functionCatalog._discover_functions()
        self._mw._populate_list()

        if self._connectors['scanning_data_logic'] is not None:
            self._grid_maker._connect_scan_logic(self._connectors['scanning_data_logic'])
        else:
            self._mw.grid_btn.setEnabled(False)
            pass

        self.show()

    def on_deactivate(self):
        self._mw.finish_script(interrupted=True)
        self._mw.close()
        self._grid_maker.close()
        for name,connector in self._connectors.items():
            if connector is not None:
                connector.disconnect()
        for name,custom in self._custom.items():
            if hasattr(custom,'shutdown'):
                custom.shutdown()

        delattr(self,'_mw')
        delattr(self,'_grid_maker')


    def show(self):
        self._mw.resize(1000, 600)
        self._mw.show()



class ScriptBuilder(QMainWindow):
    sigStartRequested = QtCore.Signal(bool)

    def __init__(self, parent):
        super().__init__()
        self.parent=parent
        self.setWindowTitle("Script Builder")
        self.catalog = self.parent._functionCatalog
        self.grid_maker = self.parent._grid_maker
        self.script = []
        self._script_meta = {}
        self.coordinate_list = None
        self.logfile_path = None
        self.folder_path = None
        self.printLogToConsole = True
        self.suppress_completion_dialog=False

        self._continue_possible = False
        self._log_open = False

        cw = QWidget()
        self.setCentralWidget(cw)

        main_layout = QHBoxLayout()
        cw.setLayout(main_layout)

        self.func_list = QListWidget()
        

        self.add_btn = gc.QPushButton("Add Function")
        self.add_btn.clicked.connect(self.add_function)

        left_layout = QVBoxLayout()
        left_layout.addWidget(self.func_list)
        left_layout.addWidget(self.add_btn)

        self.script_list = QListWidget()
        self.script_list.setDragDropMode(QListWidget.InternalMove)

        self.edit_btn = gc.QPushButton("Edit")
        self.delete_btn = gc.QPushButton("Delete")
        self.grid_btn = gc.QPushButton("Create Grid")
        self.grid_checkbox = QCheckBox('Enable')
        self.grid_checkbox.setCheckable(False)  #Disabled until grid is populated
        self.folder_btn = gc.QPushButton("Select Folder")
        self.folder_reset_btn = gc.QPushButton("New Default Folder")
        self.run_btn = gc.QPushButton("Run Script")
        self.stop_btn = gc.QPushButton("Stop Script")
        self.continue_btn = gc.QPushButton("Continue Script")
        self.save_btn = gc.QPushButton("Save Script")
        self.load_btn = gc.QPushButton("Load Script")

        self.sigStartRequested.connect(self._start_script, Qt.QueuedConnection)
        self.edit_btn.clicked.connect(self.edit_function)
        self.delete_btn.clicked.connect(self.delete_function)
        self.grid_btn.clicked.connect(self.create_grid)
        self.folder_btn.clicked.connect(self.select_folder)
        self.folder_reset_btn.clicked.connect(self.set_default_folder)
        self.run_btn.clicked.connect(self.start_script, Qt.QueuedConnection)
        self.stop_btn.clicked.connect(lambda: self.finish_script(True), Qt.QueuedConnection)
        self.continue_btn.clicked.connect(self.continue_script, Qt.QueuedConnection)
        self.save_btn.clicked.connect(self.save_script_prompt)
        self.load_btn.clicked.connect(self.load_script_prompt)

        self.progress = QProgressBar()
        self.loop_progress = QProgressBar()
        self.loop_progress.setFormat('Loop progress %v/%m')

        right_layout = QVBoxLayout()
        right_layout.addWidget(self.script_list)
        right_layout.addWidget(self.edit_btn)
        right_layout.addWidget(self.delete_btn)
        grid_layout = QHBoxLayout()
        right_layout.addLayout(grid_layout)
        grid_layout.addWidget(self.grid_btn)
        grid_layout.addWidget(self.grid_checkbox)
        folder_layout = QHBoxLayout()
        right_layout.addLayout(folder_layout)
        folder_layout.addWidget(self.folder_btn)
        folder_layout.addWidget(self.folder_reset_btn)
        right_layout.addWidget(self.progress)
        right_layout.addWidget(self.loop_progress)
        right_layout.addWidget(self.run_btn)
        right_layout.addWidget(self.stop_btn)
        right_layout.addWidget(self.continue_btn)
        right_layout.addWidget(self.save_btn)
        right_layout.addWidget(self.load_btn)

        main_layout.addLayout(left_layout)
        main_layout.addLayout(right_layout)
        self.setLayout(main_layout)

        self._set_running(False)

    def _populate_list(self):
        self.func_list.addItems(self.catalog.list_functions())

    def _set_running(self, state):
        self._running = state
        self.func_list.setEnabled(not state)
        self.script_list.setEnabled(not state)
        self.add_btn.setEnabled(not state)
        self.edit_btn.setEnabled(not state)
        self.delete_btn.setEnabled(not state)
        self.grid_btn.setEnabled(not state)
        self.grid_checkbox.setEnabled(not state)
        self.folder_btn.setEnabled(not state)
        self.folder_reset_btn.setEnabled(not state)
        self.run_btn.setEnabled(not state)
        if self._continue_possible:
            self.continue_btn.setEnabled(not state)
        else:
            self.continue_btn.setEnabled(False)
        self.stop_btn.setEnabled(state)
        self.save_btn.setEnabled(not state)
        self.load_btn.setEnabled(not state)

    def _refresh_script_order(self):
        self.script = [self.script_list.item(i).data(Qt.UserRole) for i in range(self.script_list.count())]

    def _format_entry(self, entry):
        if 'params' in entry:
            params = ", ".join(f"{k}={v}" for k, v in entry["params"].items())
            return f"{entry['name']}({params})"
        else:
            return entry["name"]

    def add_function(self):
        func_name = self.func_list.currentItem().text()
        meta = self.catalog.get_meta(func_name)

        if len(meta["params"]) != 0:
            dialog = ParamDialog(self.catalog, func_name, meta)
            if dialog.exec():
                entry = {"name": func_name, "params": dialog.get_values()}
                self.script.append(entry)
            else:
                return  #Dialog was closed.
        else:
            entry = {"name": func_name}
            self.script.append(entry)

        self.script_list.addItem(self._format_entry(entry))
        self.script_list.item(self.script_list.count()-1).setData(Qt.UserRole, entry)
        self._refresh_script_order()

    def edit_function(self):
        idx = self.script_list.currentRow()
        if idx < 0: return

        item = self.script_list.item(idx)
        entry = item.data(Qt.UserRole)
        meta = self.catalog.get_meta(entry["name"])

        if len(entry['params']) == 0:  #nothing to edit
            return

        dialog = ParamDialog(self.catalog, entry["name"], meta, entry["params"])
        if dialog.exec():
            entry["params"] = dialog.get_values()
            item.setText(self._format_entry(entry))
            self.script_list.item(idx).setData(Qt.UserRole, entry)
            self._refresh_script_order()
        else:
            return  #Dialog was closed.

    def delete_function(self):
        idx = self.script_list.currentRow()
        if idx >= 0:
            self.script_list.takeItem(idx)
            self._refresh_script_order()

    def _set_coordinate_list(self, coord_list, coord_list_CR=None):
        self.coordinate_list = coord_list
        self.coordinate_list_CR = coord_list_CR
        if coord_list is not None:
            self.grid_checkbox.setCheckable(True)
            self.grid_checkbox.setChecked(True)

    def create_grid(self):
        self.grid_maker.exec()
        self._initial_z = self.parent.scanning_logic().scanner_position['z']  #Allow to start each next point at initial z.
        self.grid_maker.sig_grid_updated.connect(self._set_coordinate_list)

    def select_folder(self):
        self.folder_path = QFileDialog.getExistingDirectory(self, "Select Folder")
        if self.folder_path == "":
            self.folder_path = None
        self.catalog.folder_path = self.folder_path

    def set_default_folder(self):
        self.folder_path = None
        QMessageBox.information(self, 'Folder reset','Set to new default folder')

    def save_script_prompt(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Script", filter="JSON (*.json)")
        if path:
            self.save_script(path)
            
    def save_script(self,path, meta={}):
        self._refresh_script_order()
        script = self.script
        if meta:
            self._script_meta.update(meta)
        if self._script_meta:
            script += [self._script_meta]
        with open(path, "w") as f:
            json.dump(script, f, indent=2)

    def load_script_prompt(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Script", filter="JSON (*.json)")
        if path:
            self.load_script(path)

    def load_script(self,path):
        with open(path) as f:
            script = json.load(f)

        self.script=[]
        for entry in script:
            if 'meta' in entry:
                self._script_meta = entry
            else:
                self.script.append(entry)

        self.script_list.clear()
        for entry in self.script:
            self.script_list.addItem(self._format_entry(entry))
            self.script_list.item(self.script_list.count()-1).setData(Qt.UserRole, entry)

    def log_result(self, result):  #Shouldn't be open more than once at a time, but just in case
        while self._log_open:  #Wait until log is free
            pass
        if self.printLogToConsole:
            print(result)
        self._log_open = True
        if self.logfile_path is not None:
            t=time.strftime('%Y%m%d_%H%M%S', time.localtime())
            with open(self.logfile_path, "a") as f:
                f.write(f'{t}: {result}'+"\n")
        self._log_open=False

    
    def _steps_per_coordinate(self):
        """Number of step executions for one coordinate, expanding (nested) loops."""
        multipliers = [1]
        total = 0
        grid_break_N=0
        for entry in self.script:
            if entry["name"] == "LOOP_END":
                total += multipliers[-1]
                if len(multipliers) > 1:
                    multipliers.pop()
            elif entry["name"] == "LOOP_START":
                total += multipliers[-1]
                try:
                    count = int(entry.get("params", {}).get("loop_count", 1))
                except (TypeError, ValueError):
                    count = 1
                multipliers.append(multipliers[-1]*max(count, 1))
            elif entry["name"] == "GRID_BREAK":
                grid_break_N+=1  #grid_break steps only execute once, not once per cooordinate.
                total += multipliers[-1]
            else:
                total += multipliers[-1]
        return total, grid_break_N

    def start_script(self, suppress_completion_dialog=False):
        """Start on the GUI thread; calls from other threads return after queuing."""
        if QtCore.QThread.currentThread() != self.thread():
            self.sigStartRequested.emit(suppress_completion_dialog)
            return
        self._start_script(suppress_completion_dialog)

    @QtCore.Slot(bool)
    def _start_script(self, suppress_completion_dialog=False):
        if self._running:
            self.parent.log.warning('Script is already running; ignoring start request')
            return
        if len(self.script)==0:
            return
        
        self._script_start_time = time.strftime('%Y%m%d_%H%M%S', time.localtime())
        if (self.folder_path is None) or (not os.path.isdir(self.folder_path)):
            try:
                self.folder_path = f'{self.parent.module_default_data_dir}/{self._script_start_time}'
                self.catalog.folder_path = self.folder_path
                os.makedirs(self.folder_path,exist_ok=True)
            except:
                self.log.error('Unable to make default folder, stopping script')
                return

        self.suppress_completion_dialog = suppress_completion_dialog

        self.logfile_path = f"{self.folder_path}/log_{self._script_start_time}.txt"

        if (self.coordinate_list is None) or (not self.grid_checkbox.isChecked()):
            self._coordinate_list = [[self.parent.scanning_logic().scanner_position[coord] for coord in ['x','y','z']]]
            self._coord_labels = [None]
        else:
            self._coordinate_list = [coordI+[self._initial_z] for coordI in self.coordinate_list]
            self._coord_labels = self.coordinate_list_CR
            self.grid_maker.save_plot(f"{self.folder_path}/plot_{self._script_start_time}.png")

        self._refresh_script_order()
        self._set_running(True)

        steps_per_coordinate,grid_break_N = self._steps_per_coordinate() 
        if len(self._coordinate_list)>1:
            total = len(self._coordinate_list)*steps_per_coordinate-grid_break_N
        else:
            total = steps_per_coordinate

        self.progress.setMaximum(max(total, 1))
        self._steps_done = 0
        self.catalog._loop_list.clear()  #Drop loops left over from an interrupted run
        
        self._current_coord_idx = 0
        self._current_script_idx = 0
        self._grid_break_start_idx=0
        self._grid_break_enabled=False

        self.log_result(f'Starting scan of {len(self._coordinate_list)} coordinates:')
        #for ii,coords in enumerate(self._coordinate_list):
            #self.log_result(f'{ii+1} : {coords}')

        self.catalog.sigFuncComplete.connect(self.next_script_step, Qt.QueuedConnection)  #Connect function completion signal to next step
        
        self._continue_possible = True
        self.next_script_step(no_increment=True)  #Start first step

    @QtCore.Slot()
    def continue_script(self):
        print('Continuing?',self._continue_possible)
        if self._continue_possible:
            self.log_result(f'Continuing scan of {len(self._coordinate_list)} coordinates:')
            self.catalog.sigFuncComplete.connect(self.next_script_step, Qt.QueuedConnection)  #Connect function completion signal to next step
            self._set_running(True)
            #Go back to previous step
            self._steps_done = max((0,self._steps_done-1))
            if self._current_script_idx==0:   
                if self._current_coord_idx>0:
                    self._current_coord_idx+=-1
                    self._current_script_idx = len(self.script)-1
            else:
                self._current_script_idx+=-1
            self.next_script_step(no_increment=True)


    @QtCore.Slot()
    def next_script_step(self, result=None, no_increment=False):
        if not self._running: return  # Something called this after script was stopped, ignore.
        try:
            if result is not None:
                self.log_result(result)

            if not no_increment:
                self._steps_done += 1
                self._current_script_idx += 1
                if (self._current_script_idx < len(self.script)):
                    grid_break = (self.script[self._current_script_idx]['name']=='GRID_BREAK') and (len(self._coordinate_list)>1)
                    self._grid_break_enabled = self._grid_break_enabled or grid_break   # Sets to true if any grid_breaks in this script.
                else:
                    grid_break=False

                if (self._current_script_idx >= len(self.script)) or grid_break:
                    current_idx = self._current_script_idx
                    self._current_script_idx = self._grid_break_start_idx
                    self._current_coord_idx += 1
            self.progress.setValue(self._steps_done)
            
                
            if (self._current_script_idx == self._grid_break_start_idx): # Goto location and update grid_maker lists
                if self.grid_checkbox.isChecked():
                    if self._current_coord_idx < len(self.coordinate_list):  #Regular increment to next coordinate
                        self.grid_maker.update_done(self.coordinate_list[:self._current_coord_idx], self.coordinate_list[self._current_coord_idx])
                    elif grid_break:  #Last coordinate step at grid break, go to next section and reset complete display
                        self._current_coord_idx=0
                        self._current_script_idx = current_idx+1 #Go to step after grid_break
                        self._grid_break_start_idx = current_idx
                        self.grid_maker.update_done(None, self.coordinate_list[self._current_coord_idx])
                    else: #Last coordinate at end of script
                        self.grid_maker.update_done(self.coordinate_list[:self._current_coord_idx], None)
                
                if self._current_coord_idx >= len(self._coordinate_list): #needs to be outside grid_maker conditional list
                    self.finish_script()
                    return

                coords = {}
                coords['x']=self._coordinate_list[self._current_coord_idx][0]
                coords['y']=self._coordinate_list[self._current_coord_idx][1]
                coords['z']=self._coordinate_list[self._current_coord_idx][2]
                self.parent.scanning_logic().set_target_position(coords, move_blocking=True)
                self.log_result(f'{self._current_coord_idx+1}/{len(self._coordinate_list)} Moved to : {coords}')

        
            self.script_list.setCurrentRow(self._current_script_idx)
            QApplication.processEvents()
            entry = self.script[self._current_script_idx]
            self.log_result(f'Starting script step: {entry}')

            self.catalog.call(entry, coord_label=self._coord_labels[self._current_coord_idx])

        except Exception as e:
            self.finish_script(error=e)
            return
        

    def finish_script(self,interrupted=False,error=None):
        if not self._running:
            return
        try: 
            self.catalog.sigFuncComplete.disconnect(self.next_script_step)
        except:
            pass  #In case it was disconnected somehow already.
        if interrupted:
            self.catalog.finish(True)
            self.log_result("Script execution interrupted by user")
            if not self.suppress_completion_dialog:
                QMessageBox.information(self, "Done", "Execution interrupted by user")
        elif error is not None:
            self.catalog.finish(True)
            self.log_result(f"Script execution failed due to error: {error}")
            if not self.suppress_completion_dialog:
                QMessageBox.information(self, "Script error", f"Script execution failed due to error:\n{error}")
        else:
            self._continue_possible = False
            self.catalog.finish(False)
            self.log_result("Script execution complete")
            self.save_script(self.folder_path+f"/script_{self._script_start_time}.json")
            if not self.suppress_completion_dialog:
                QMessageBox.information(self, "Done", "Execution complete, selected folder reset.")
            self.folder_path = None  #Assume that next execution needs a new folder.
        self._set_running(False)

        self.logfile_path = None
        
        



# ---------------------- MAIN ----------------------
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ScriptBuilder()
    window.resize(1000, 600)
    window.show()
    sys.exit(app.exec())
