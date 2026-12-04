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

class PicoWorker(QtCore.QObject):

    sigWorkerFinished = QtCore.Signal(object)
    sigAcquireData = QtCore.Signal()
    sigAcquireG2 = QtCore.Signal(int,int,int,str)
    dummyMode = False  # For testing offline.

    def __init__(self, deviceini=None):
        super().__init__()
        self._deviceini = deviceini
        self.startup()
        
    def startup(self):
        self._running = False
        self.result = None
        self.max_time = 30000 #ms

            
        self._thread = QtCore.QThread()
        self.moveToThread(self._thread)
        self._thread.start()

        if self.dummyMode:
            self.sn = None
            self.sigAcquireData.connect(self.acquire_data_dummy, QtCore.Qt.ConnectionType.QueuedConnection)
            self.sigAcquireG2.connect(self.acquire_data_dummy, QtCore.Qt.ConnectionType.QueuedConnection)
        else:
            self.sn = snAPI(systemIni=systemini)
            self.sn.getDevice()
            self.sn.setLogLevel(logLevel=LogLevel.DataFile, onOff=True)
            self.sn.initDevice(MeasMode.T2)
            self.sn.loadIniConfig(self._deviceini)
            #self.sn.device.setSyncChannelOffset(-65000)
            self.sigAcquireData.connect(self.acquire_data, QtCore.Qt.ConnectionType.QueuedConnection)
            self.sigAcquireG2.connect(self.acquire_g2, QtCore.Qt.ConnectionType.QueuedConnection)
        self._running = True

    def shutdown(self):
        self.sigAcquireData.disconnect()
        self.sigAcquireG2.disconnect()
        if self._thread is None:
            return
        #self._stop = True      # Implement measurement interruption?
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self.sn.exitAPI()
        self._running = False
        

    @QtCore.Slot()
    def acquire_data(self):
        try:
            # with nidaqmx.Task() as task:
                # task.ao_channels.add_ao_voltage_chan("Dev1/ao3", min_val=0.0, max_val=5.0)
                # task.write(0)
            #sleep(0.1)
            self.sn.histogram.measure(acqTime=self.max_time, savePTU=False)

            counts, bins = self.sn.histogram.getData()
            counts = counts[1]
            self.data = np.array([bins, counts]).T
            self.data_timestamp = datetime.now()
            self.sigWorkerFinished.emit(None)
        except Exception as e:
            self.sigWorkerFinished.emit(e)
        

        # with nidaqmx.Task() as task:
            # task.ao_channels.add_ao_voltage_chan("Dev1/ao3", min_val=0.0, max_val=5.0)
            # task.write(3)
        #sleep(0.1)
        
    @QtCore.Slot()
    def acquire_g2(self, windowsize_ps, binsize_ps, acquisition_time_ms, root_dir=None):
        try:
            self.g2_timestamp = datetime.now()
            self.g2_metadata = {
                'windowsize_ps' : windowsize_ps, 
                'binsize_ps' : binsize_ps,
                'acquisition_time_ms' : acquisition_time_ms
            }
            self.sn.correlation.setG2Parameters(0, 1, windowsize_ps, binsize_ps, False)
            if root_dir is not None:
                filename = f'{self.g2_timestamp.strftime('%f')[:-3]}_PicoT2_raw.ptu'
                self.sn.setPTUFilePath(os.path.join(root_dir,filename))
                savePTU=True
            else:
                savePTU=False
            self.sn.correlation.measure(acquisition_time_ms,savePTU=savePTU)
            
            while not self.sn.correlation.isFinished():
                sleep(0.1)
                
            data, bins = self.sn.correlation.getG2Data()
            data = data[:-1]
            bins = bins[:-1]  #Always empty
            self.g2_data = np.array([bins,data]).T
            
            self.sigWorkerFinished.emit(None)
        
        except Exception as e:
            self.sigWorkerFinished.emit(e)

    @QtCore.Slot()
    def acquire_data_dummy(self, *args):
        sleep(5)
        bins = np.arange(100)/10
        counts = np.random.random_integers(1,1000,len(bins))
        self.data = np.array([bins,counts]).T
        self.data_timestamp = datetime.now()
        self.g2_data = self.data
        self.g2_timestamp = datetime.now()
        self.sigWorkerFinished.emit(None)
    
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
        timestamp = self.data_timestamp
        mstag = timestamp.strftime('%f')[:-3]
        nametag = f'{mstag}_PicoLifetime_raw'
        

        file_path, _, _ = data_storage.save_data(self.data,
                                                 # metadata=metadata,
                                                 nametag=nametag,
                                                 timestamp=timestamp,
                                                 column_headers=column_headers,
                                                 column_dtypes=float)

        figure = plt.figure()
        plt.plot(self.data[:,0],self.data[:,1])
        plt.grid()
        plt.xlim([0, 2e6])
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