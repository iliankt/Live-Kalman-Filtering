WARNING: This project is for educational purpose ONLY. This given signals are not for investment/trading purpose, and just serve as a nice
visualisation tool to anyone who want to study more about the Ornstein-Uhlenbeck model.

This project is an application that shows the live 30 seconds OHLC bars of the SPY market. A Kalman Filter is applied on a Ornstein-Uhlenbeck 
model to adapt the parameters of this model on the obtained live data.

To run this code, you'll need the usual numpy and matplotlib libraries, as well as the ibapi library, and the tkinter library to to build the 
interface.

You'll also need to run locally the Interactive Broker Trader Workstation, and set up the API in your setting in order for this to work.

Report : https://iliankt.github.io/Portfolio/KalmanLiveSurface.pdf

