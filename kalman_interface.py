import threading
import time
from collections import deque
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from datetime import datetime
from datetime import timedelta
import tkinter as tk
from tkinter import ttk, messagebox
from ibapi.contract import Contract
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import numpy as np
from matplotlib.patches import Rectangle

class IBApp(EClient,EWrapper):

    def __init__(self, callback=None):
        EClient.__init__(self,self)
        self.ask_price = None
        self.bid_price = None
        self.callback = callback
        self.last_price = None
        self.mid_price = None
        self.last_size = None
        self.timestamp = None
        self.hist_mid = []
        self.contract = Contract()
        self.historical_data = {}
        self.ready = threading.Event()
        self.chain_resolved = threading.Event()
        self.hist_done = threading.Event()

    def error(self,reqId,errorCode,errorString,advancedOrderRejectJson=""):
        if errorCode in [2104,2106,2158,2176]:
            return
        
        if errorCode == 10167:
            print("Note: Using Delayed Market Data")
            return
        
        print(f"Error | ReqId : {reqId} | ErrorCode : {errorCode}")
        print(f"Msg : {errorString}")

    def historicalData(self, reqId, bar):
        if reqId not in self.historical_data:
            self.historical_data[reqId] = []
        else:
            bar_time = datetime.strptime(bar.date, "%Y%m%d  %H:%M:%S")
            self.historical_data[reqId].append({'Time' : bar_time, 'Open' : bar.open, 'High':bar.high, 'Low':bar.low, 'Close':bar.close})
        self.historical_data[reqId] = self.historical_data[reqId][-60:]
        

    def historicalDataEnd(self, reqId, start, end):
        self.hist_done.set()

    def update_mid(self):
        if self.ask_price != None and self.bid_price != None and self.mid_price != (self.bid_price + self.ask_price)/2:
            self.timestamp = datetime.now()
            self.mid_price = (self.bid_price + self.ask_price)/2
            self.hist_mid.append((self.mid_price,self.timestamp))


    def tickPrice(self, reqId, tickType, price, attrib):
        if price <=0:
            return
        
        if tickType == 66:
            self.bid_price = price
        
        if tickType == 67:
            self.ask_price = price
        
        if tickType == 68:
            self.last_price = price
            if self.callback:
                    self.callback('price',price,datetime.now())
        
        self.update_mid()

    def tickSize(self, reqId, tickType, size):
        if tickType == 5:
            self.last_size = size

    def nextValidId(self, orderId):
        print("IB connection ready")
        self.ready.set()
        self.reqMarketDataType(3)

        self.contract.symbol = "SPY"
        self.contract.secType = "STK"
        self.contract.exchange = "SMART"
        self.contract.currency = "USD"

        self.reqMktData(1, self.contract, "", False, False, [])
        self.reqHistoricalData(2,self.contract,"","3600 S","30 secs","MIDPOINT",0,1,False,[])
    
class LiveInterfaceKalman():

    def __init__(self,root):
        self.root = root
        self.root.title('Live Market Kalman Calibration')
        self.root.geometry('1200x800')
        self.root.configure(bg='#0d1177')

        self.style = ttk.Style()
        self.style.theme_use('clam')
        self.style.configure(".", background="#1e1e1e", foreground = '#ffffff', fieldbackground="#2a2a2a")
        self.style.configure("TFrame", background = "#1e1e1e")
        self.style.configure("TLabel", background = "#1e1e1e", foreground = '#ffffff')
        self.style.configure("TLabelframe", background = "#1e1e1e", foreground = '#ffffff')
        self.style.configure("TLabelframe.Label", background = "#1e1e1e", foreground = '#ffffff')
        self.style.configure("TButton", background = "#2a2a2a", foreground = '#ffffff', padding=6)

        self.main_frame = None
        self.on_tick_data = None

        self.ib_app = IBApp(callback=self.on_tick_data)
        self.connected = False
        self.streaming = False

        self.bar_duration = 30
        self.max_bars = 60
        self.past_bars = []
        self.ohlc_bars = deque(maxlen=self.max_bars)
        self.current_bar = None
        self.bar_start_time = None
        self.price_history = deque(maxlen=100)
        self.last_update_time = None
        self.regime_model = None

        self.bar_lock = threading.Lock()
        self.update_thread = None
        self.running = False

        self.kalman_estimator = None
        self.kalmanDeque = deque(maxlen=self.max_bars)



        self.setup_ui()
        self.update_market()
        self.update_OHLC()
        self.update_chart()
    
    def initKalman(self):
        self.ib_app.hist_done.wait()
        if 2 in self.ib_app.historical_data and len(self.ib_app.historical_data[2]) > 0:
            self.kalman_estimator = KalmanEstimator(self.ib_app.historical_data[2])
            for i in range(len(self.kalman_estimator.closeList) - 1):
                S_prev = self.kalman_estimator.closeList[i]
                S_new = self.kalman_estimator.closeList[i+1]
                self.kalman_estimator.predict()
                self.kalman_estimator.update(S_prev, S_new)
                self.kalmanDeque.append(self.kalman_estimator.mu)

    
    
    def setup_ui(self):
            self.root.columnconfigure(0,weight=1)
            self.root.rowconfigure(0,weight=1)
            self.main_frame = ttk.Frame(self.root)

            self.main_frame.grid(row=0,column=0, sticky='nsew')

            self.main_frame.columnconfigure(0, weight=1)
            self.main_frame.columnconfigure(1, weight=3)
            self.main_frame.rowconfigure(0,weight=1)
            self.main_frame.rowconfigure(1,weight=1)
            self.main_frame.rowconfigure(2,weight=1)
        
            self.control_frame = ttk.LabelFrame(self.main_frame, text='Control')
            self.market_frame = ttk.LabelFrame(self.main_frame, text='Market')
            self.chart_frame = ttk.LabelFrame(self.main_frame, text='Chart')
            self.log_frame = ttk.LabelFrame(self.main_frame, text='Log')

            self.control_frame.grid(row=0,column=0, columnspan=2, sticky='nsew')
            self.market_frame.grid(row=1,column=0,sticky='nsew')
            self.chart_frame.grid(row=1,column=1,sticky='nsew')
            self.log_frame.grid(row=2,column=0, columnspan=2, sticky='nsew')

            def setup_market(self):
                self.bid_label = ttk.Label(self.market_frame, text = "Bid")
                self.ask_label = ttk.Label(self.market_frame, text = "Ask")
                self.last_price_label = ttk.Label(self.market_frame, text = "Last Price")

                self.bid_value_label = ttk.Label(self.market_frame, text= "--")
                self.ask_value_label = ttk.Label(self.market_frame, text= "--")
                self.last_value_label = ttk.Label(self.market_frame, text= "--")

                self.bid_label.grid(row=0,column=0,sticky="w")
                self.ask_label.grid(row=1,column=0,sticky="w")
                self.last_price_label.grid(row=2,column=0,sticky="w")

                self.bid_value_label.grid(row=0, column=1,sticky="e",)
                self.ask_value_label.grid(row=1, column=1,sticky="e")
                self.last_value_label.grid(row=2, column=1,sticky="e")

            def setup_control(self):
                self.connect_button = ttk.Button(self.control_frame, text='Connect', command=self.connect_ib)
                self.control_frame.columnconfigure(0, weight=1)
                self.control_frame.columnconfigure(2, weight=1)
                self.control_frame.rowconfigure(0, weight=1)
                self.control_frame.rowconfigure(2, weight=1)
                self.connect_button.grid(row=1,columnspan=3, sticky="n")
            
            def setup_chart(self):
                self.chart_frame.columnconfigure(0, weight=1)
                self.chart_frame.rowconfigure(0, weight=1)
                self.fig = Figure(figsize=(6,4), dpi=100)
                self.fig.set_facecolor("#1e1e1e")
                self.ax = self.fig.add_subplot(111)
                self.ax.set_facecolor("#1e1e1e")
                self.canvas = FigureCanvasTkAgg(self.fig, master=self.chart_frame)
                self.canvas_widget = self.canvas.get_tk_widget()
                self.canvas_widget.grid(row=0, column=0, sticky="nsew")
                self.canvas.draw()

            setup_control(self)
            setup_market(self)
            setup_chart(self)
    
    def update_market(self):
        self.bid_value_label.config(text=self.ib_app.bid_price)
        self.ask_value_label.config(text=self.ib_app.ask_price)
        self.last_value_label.config(text=self.ib_app.last_price)
        self.root.after(30, self.update_market)

    def connect_ib(self):
        if not self.connected:
            self.connected = not self.connected
            self.ib_app.connect('127.0.0.1', 7497, clientId=35)
            print("Starting")
            self.ib_thread = threading.Thread(target=self.ib_app.run, daemon=True)
            self.ib_thread.start()
            self.kalman_thread = threading.Thread(target=self.initKalman,daemon = True)
            self.kalman_thread.start()
            print("Started")
    
    def get_bar_start(self, ts):
        floored_second = (ts.second // self.bar_duration) * self.bar_duration
        return ts.replace(second=floored_second, microsecond=0)

    def update_OHLC(self):
        events = self.ib_app.hist_mid
        self.ib_app.hist_mid = []
        for price, ts in events:
            bar_start = self.get_bar_start(ts)
            if self.current_bar is None :
                self.bar_start_time = bar_start
                self.current_bar = {'Time' : self.bar_start_time,'Open' : price, 'High': price, 'Low': price, 'Close': price}
                continue
            elif bar_start == self.bar_start_time:
                self.current_bar['High'] = max(self.current_bar['High'], price)
                self.current_bar['Low'] = min(self.current_bar['Low'], price)
                self.current_bar['Close'] = price
                continue

            last_close = self.current_bar["Close"]
            self.ohlc_bars.append(self.current_bar)

            print("BAR CLOSED")
            if self.kalman_estimator is not None:
                S_prev = self.current_bar['Close']
                S_new = price
                self.kalman_estimator.predict()
                self.kalman_estimator.update(S_prev,S_new)
                self.kalmanDeque.append(self.kalman_estimator.mu)
            print(f"Time:  {self.current_bar['Time'].strftime('%H:%M:%S')}")
            print(f"Open:  {self.current_bar['Open']}")
            print(f"High:  {self.current_bar['High']}")
            print(f"Low:   {self.current_bar['Low']}")
            print(f"Close: {self.current_bar['Close']}")
            print("-" * 30)

            next_bar_time = self.bar_start_time + timedelta(seconds=self.bar_duration)

            while next_bar_time < bar_start:
                synthetic_bar = {
                    "Time": next_bar_time,
                    "Open": last_close,
                    "High": last_close,
                    "Low": last_close,
                    "Close": last_close,
                }
                self.ohlc_bars.append(synthetic_bar)

                print("SYNTHETIC BAR")
                print(f"Time:  {synthetic_bar['Time'].strftime('%H:%M:%S')}")
                print(f"Open:  {synthetic_bar['Open']}")
                print(f"High:  {synthetic_bar['High']}")
                print(f"Low:   {synthetic_bar['Low']}")
                print(f"Close: {synthetic_bar['Close']}")
                print("-" * 30)

                next_bar_time += timedelta(seconds=self.bar_duration)

            self.bar_start_time = bar_start
            self.current_bar = {
                "Time": bar_start,
                "Open": price,
                "High": price,
                "Low": price,
                "Close": price,
            }
        

        self.root.after(30, self.update_OHLC)

    def update_chart(self):
        self.ax.clear()
        historical_bars = self.ib_app.historical_data.get(2, []) + list(self.ohlc_bars)
        bar_to_plot = []
        if self.current_bar is not None:
            bar_to_plot = historical_bars + [self.current_bar]
        else:
            bar_to_plot = historical_bars

        bar_to_plot = bar_to_plot[-self.max_bars:] 
        time_to_plot = [bar['Time'] for bar in bar_to_plot] 
        closedPrices = []

        for i,bar in enumerate(bar_to_plot):
            if bar['Close'] >= bar['Open']:
                color = "green"
            else:
                color = "red"
            self.ax.plot([i,i],[bar['Low'],bar['High']],color='white')
            x=i
            y=min(bar['Open'],bar['Close'])
            width=0.6
            height = max(abs(bar["Close"] - bar["Open"]), 0.001) 
            rect = Rectangle((x - width/2 , y),width,height,facecolor=color,edgecolor=color,zorder=10)
            closedPrices.append(bar['Close'])
            self.ax.add_patch(rect)
        
        index = len(bar_to_plot) - len(self.kalmanDeque)

        predictOU = []
        
        if self.kalman_estimator is not None:
            kalmanList = list(self.kalmanDeque)
            n = min(len(kalmanList), len(bar_to_plot))
            muHist = np.mean(closedPrices)
            self.ax.axhline(muHist)
            self.ax.axhline(self.kalman_estimator.mu,linestyle='--',color="#7A7979")
            x_coords = range(len(bar_to_plot) - n, len(bar_to_plot))
            self.ax.scatter(x_coords, kalmanList[-n:],color="#ECA203",s=30,zorder=11)
            predictCoords = range(len(bar_to_plot),len(bar_to_plot) + 5)
            for k in range(1,6):
                predictOU.append(self.kalman_estimator.mu + (bar_to_plot[-1]['Close'] - self.kalman_estimator.mu)*np.exp(-self.kalman_estimator.kappa*k*self.kalman_estimator.deltaT))
            self.ax.scatter(predictCoords,predictOU,color="#7507C9",s=30,zorder = 10)


        self.ax.ticklabel_format(axis='y', style='plain', useOffset=False)
        self.fig.autofmt_xdate()

        self.ax.set_title("Mid Price")
        self.ax.set_xlabel("Time")
        self.ax.set_ylabel("Price")

        self.ax.spines['bottom'].set_color('white')
        self.ax.spines['top'].set_color('white')
        self.ax.spines['left'].set_color('white')
        self.ax.spines['right'].set_color('white')

        self.ax.xaxis.label.set_color('white')
        self.ax.yaxis.label.set_color('white')

        self.ax.tick_params(colors='white')

        self.ax.title.set_color('white')

        self.canvas.draw()


        self.root.after(30, self.update_chart)

class KalmanEstimator():

    def __init__(self,histCandles):
        self.closeList = [candle['Close'] for candle in histCandles]
        self.mu = np.mean(self.closeList)
        self.sigma = np.std(np.diff(np.log(self.closeList)))
        self.kappa = 0.5
        self.x = np.array([[self.kappa],
                           [self.mu],
                           [self.sigma]],dtype=float)
        
        self.R = np.array([[np.var(np.diff(self.closeList))*10]])
        self.P = np.diag([1e-2,1,1e-2])
        self.Q = np.diag([0.3,1,1e-2])
        self.F = np.diag([1,1,1])
        self.deltaT = 1
        self.K = None
        self.innov = None

    def predict(self):
        self.P = self.P + self.Q

    def update(self,S_prev,S_new):
        self.H = np.array([[self.deltaT*np.exp(-self.kappa*self.deltaT)*(self.mu - S_prev), 1 - np.exp(-self.kappa*self.deltaT), 0]])
        self.K = self.P @ self.H.T @ np.linalg.inv(self.H @ self.P @ self.H.T + self.R)
        self.innov =np.array([[S_new - (np.exp(-self.kappa*self.deltaT)*S_prev + self.mu*(1-np.exp(-self.kappa*self.deltaT)))]])
        self.x = self.x + self.K @ self.innov
        self.P = (np.eye(3)- self.K @ self.H) @ self.P
        self.kappa, self.mu, self.sigma = self.x.flatten()



if __name__ == "__main__":
    root = tk.Tk()
    app = LiveInterfaceKalman(root)
    root.mainloop()