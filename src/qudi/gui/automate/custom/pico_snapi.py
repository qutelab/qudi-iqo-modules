from snAPI.Main import *
from qudi.util.datastorage import TextDataStorage
import nidaqmx
from time import sleep
from PySide6 import QtCore
import numpy as np
from datetime import datetime
import matplotlib.pyplot as plt
import os

systemini = os.environ.get('CONDA_PREFIX')+r"\Lib\site-packages\snAPI\system.ini"

class Picoharp(QtCore.QObject):

    sigWorkerFinished = QtCore.Signal(object)
    sigAcquireLifetime = QtCore.Signal(int,int,str)
    sigAcquireG2 = QtCore.Signal(int,int,int,str)
    sigInterrupt = QtCore.Signal()
    dummyMode = False  # For testing offline.


    def __init__(self, deviceini=None):
        super().__init__()
        self._deviceini = deviceini
        self.startup()
        
    def startup(self):
        self._running = False
        self.result = None
        self.max_time = 30000 #ms

        self._worker = self.PicoWorker(self)

        if self.dummyMode:
            self.sn = None
            self.sigAcquireLifetime.connect(self._worker.acquire_data_dummy, QtCore.Qt.ConnectionType.QueuedConnection)
            self.sigAcquireG2.connect(self._worker.acquire_data_dummy, QtCore.Qt.ConnectionType.QueuedConnection)
            self.sigInterrupt.connect(self._interrupt)
        else:
            self.sn = snAPI(systemIni=systemini)
            self.sn.getDevice()
            self.sn.setLogLevel(logLevel=LogLevel.DataFile, onOff=True)
            #self.sn.device.setSyncChannelOffset(-65000)
            self.sigAcquireLifetime.connect(self._worker.acquire_lifetime_worker, QtCore.Qt.ConnectionType.QueuedConnection)
            self.sigAcquireG2.connect(self._worker.acquire_g2_worker, QtCore.Qt.ConnectionType.QueuedConnection)
            self.sigInterrupt.connect(self._interrupt)

        self._running = True

    def shutdown(self):
        self.sigAcquireLifetime.disconnect()
        self.sigAcquireG2.disconnect()
        self.sigInterrupt.disconnect()
        if self._worker.thread is None:
            return
        self._worker.thread.quit()
        self._worker.thread.wait()
        self._worker.thread = None
        if not self.dummyMode:
            self.sn.exitAPI()
        self._running = False
        
    def _interrupt(self):
        if self._worker._measurementRunning:
            self._worker._interruptRequested = True
    
    def save_count_rate(self,root_dir,metadata={}):
        sleep(0.11)
        count_rates = self.sn.filter.getMainRates()
        data_storage = TextDataStorage(root_dir=root_dir,
                                       column_formats='.15e')

        column_headers = ['CountRate-Sync','CountRate-Ch1']
        timestamp = datetime.now()
        mstag = timestamp.strftime('%f')[:-3]
        nametag = f'{mstag}_PicoCountRate_raw'
        
        
        file_path, _, _ = data_storage.save_data(np.array([count_rates]),
                                                 # metadata=metadata,
                                                 nametag=nametag,
                                                 timestamp=timestamp,
                                                 metadata=metadata,
                                                 column_headers=column_headers,
                                                 column_dtypes=float)

    def save_data(self,root_dir, metadata={}):
        data_storage = TextDataStorage(root_dir=root_dir,
                                       column_formats='.15e')

        column_headers = ['Bins','Counts']
        timestamp = self.lifetime_timestamp
        mstag = timestamp.strftime('%f')[:-3]
        nametag = f'{mstag}_PicoLifetime_raw'

        metadata.update(self.lifetime_metadata)

        file_path, _, _ = data_storage.save_data(self.lifetime_data,
                                                 nametag=nametag,
                                                 timestamp=timestamp,
                                                 metadata=metadata,
                                                 column_headers=column_headers,
                                                 column_dtypes=float)

        figure = plt.figure()
        plt.plot(self.lifetime_data[:,0],self.lifetime_data[:,1])
        plt.grid()
        #plimit = self.lifetime_data[:,0][::-1][self.lifetime_data[:,1][::-1]>0][0]
        #plt.xlim([0, plimit])
        plt.xlabel('ns')

        fig_path = f"{file_path.rsplit('_raw.', 1)[0]}"
        data_storage.save_thumbnail(figure, file_path=fig_path)

        return file_path
        

    def save_g2_data(self,root_dir, metadata={}):
        data_storage = TextDataStorage(root_dir=root_dir,
                                       column_formats='.15e')

        column_headers = ['Bins','Counts']
        timestamp = self.g2_timestamp
        mstag = timestamp.strftime('%f')[:-3]
        nametag = f'{mstag}_PicoG2'

        metadata.update(self.g2_metadata)

        file_path, _, _ = data_storage.save_data(self.g2_data,
                                                 # metadata=metadata,
                                                 nametag=nametag,
                                                 timestamp=timestamp,
                                                 metadata=metadata,
                                                 column_headers=column_headers,
                                                 column_dtypes=float)

        figure = plt.figure()
        plt.plot(self.g2_data[:,0]*1e9,self.g2_data[:,1])
        plt.grid()
        plt.xlabel('ns')

        fig_path = f"{file_path.rsplit('_raw.', 1)[0]}"
        data_storage.save_thumbnail(figure, file_path=fig_path)

        return file_path


    class PicoWorker(QtCore.QObject):
        def __init__(self, parent):
            super().__init__()
            self.parent = parent
            self.thread = QtCore.QThread()
            self.moveToThread(self.thread)
            self.thread.start()
            
            self._measurementRunning = False
            self._interruptRequested = False

        @QtCore.Slot()
        def acquire_lifetime(self, acquisition_time_ms, binning_2pN, root_dir=None):
            try:
                if self._measurementRunning:
                    raise RuntimeError('Measurement already running, cannot start')
                self._measurementRunning = True
                self.parent.sn.initDevice(MeasMode.T3)
                self.parent.sn.loadIniConfig(self._deviceini)
                self.parent.sn.device.setBinning(binning_2pN)
                self.parent.lifetime_timestamp = datetime.now()
                self.parent.lifetime_metadata = {
                    'acquisition_time_ms' : acquisition_time_ms,
                    'binning_2pN' : binning_2pN,
                }
                if root_dir is not None:
                    filename = f'{self.lifetime_timestamp.strftime('%Y%m%d-%H%M-%S_%f')[:-3]}_PicoT3_raw.ptu'
                    self.parent.sn.setPTUFilePath(os.path.join(root_dir,filename))
                    savePTU=True
                else:
                    savePTU=False
                self.parent.sn.histogram.measure(acqTime=acquisition_time_ms, waitFinished=False, savePTU=savePTU)

                while not self.parent.sn.histogram.isFinished():
                    if self._interruptRequested:
                        self.parent.sn.histogram.stopMeasure()
                        self.parent.sigWorkerFinished.emit('Acquisition interrupted')
                        self._interruptRequested=False
                        return
                    sleep(0.1)

                counts, bins = self.parent.sn.histogram.getData()
                counts = counts[1]
                nz = np.flatnonzero(counts)  #Find last non-zero entry
                lastIdx = nz[-1] if nz.size else None
                self.parent.lifetime_data = np.array([bins[:lastIdx], counts[:lastIdx]]).T
                
                self._measurementRunning = False
                self.parent.sigWorkerFinished.emit(None)
            except Exception as e:
                self.parent.sigWorkerFinished.emit(e)
            
        @QtCore.Slot()
        def acquire_g2(self, acquisition_time_ms, windowsize_ps, binsize_ps, root_dir=None):
            try:
                if self._measurementRunning:
                    raise RuntimeError('Measurement already running, cannot start')
                self._measurementRunning = True
                self.parent.g2_timestamp = datetime.now()
                self.parent.g2_metadata = {
                    'acquisition_time_ms' : acquisition_time_ms,
                    'windowsize_ps' : windowsize_ps, 
                    'binsize_ps' : binsize_ps,
                }
                self.parent.sn.initDevice(MeasMode.T2)
                self.parent.sn.loadIniConfig(self._deviceini)
                self.parent.sn.correlation.setG2Parameters(0, 1, windowsize_ps, binsize_ps, False)
                if root_dir is not None:
                    filename = f'{self.g2_timestamp.strftime('%Y%m%d-%H%M-%S_%f')[:-3]}_PicoT2_raw.ptu'
                    self.parent.sn.setPTUFilePath(os.path.join(root_dir,filename))
                    savePTU=True
                else:
                    savePTU=False
                self.parent.sn.correlation.measure(acquisition_time_ms, waitFinished=False, savePTU=savePTU)
                
                while not self.parent.sn.correlation.isFinished():
                    if self._interruptRequested:
                        self.parent.sn.correlation.stopMeasure()
                        self.parent.sigWorkerFinished.emit('Acquisition interrupted')
                        self._interruptRequested=False
                        return
                    sleep(0.1)
                    
                data, bins = self.parent.sn.correlation.getG2Data()
                data = data[:-1]
                bins = bins[:-1]  #Always empty
                self.parent.g2_data = np.array([bins,data]).T
                self._measurementRunning = False
                
                self.parent.sigWorkerFinished.emit(None)
            
            except Exception as e:
                self.parent.sigWorkerFinished.emit(e)
        
        @QtCore.Slot()
        def acquire_data_dummy(self, *args):
            self._measurementRunning=True
            for ii in range(50):
                if self._interruptRequested:
                    print('Dummy interrupted')
                    self.parent.sigWorkerFinished.emit('Acquisition interrupted')
                    self._interruptRequested=False
                    return
                sleep(0.1)
            bins = np.arange(100)/10
            counts = np.random.random_integers(1,1000,len(bins))
            data = np.array([bins,counts]).T
            self.parent.lifetime_data = data
            self.parent.lifetime_timestamp = datetime.now()
            self.parent.lifetime_metadata = {}
            self.parent.g2_data = data
            self.parent.g2_timestamp = datetime.now()
            self.parent.g2_metadata = {}
            self._measurementRunning=False
            self.parent.sigWorkerFinished.emit(None)