import flet as ft
import nfc  # Swapped from py122u to raw nfcpy
import socketio
import eventlet
import asyncio
import os
from escpos.printer import Usb
from time import strftime

VALID_TOKENS = {"klepontech123123!"}
task_running = False
running = True  # Flag to control the loop
lastCardUID = ''
clf = None  # Global ContactlessFrontend handle instead of py122u reader

# ---------------------------------------------------------------------------
# HARDWARE INITIALIZATION AT RUNTIME (PREVENTS DUAL-CLAIM CRASHES)
# ---------------------------------------------------------------------------
try:
    print("Initializing ACR122U hardware layer via WinUSB...")
    clf = nfc.ContactlessFrontend('usb')
    print(f"Success! Driver claimed device context: {clf}")
except Exception as usb_err:
    print(f"Warning: Could not instantly initialize USB link at startup ({usb_err}). Will retry in loop.")
    clf = None

# ---------------------------------------------------------------------------
# WinUSB / nfcpy Hardware Lifecycle Management
# ---------------------------------------------------------------------------
def is_nfc_reader_connected():
    global clf
    try:
        # Simply check if the shared instance remains populated and actively bound to a USB endpoint descriptor
        if clf is not None and getattr(clf, 'device', None) is not None:
            return True
        return False
    except Exception as err:
        print(f"Health check structural failure: {err}")
        if clf:
            try:
                clf.close()
            except Exception:
                pass
        clf = None  # Force full clean re-creation next iteration if unplugged
        return False


def is_ecspos_connected():
    p = None
    try:
        p = Usb(0x04b8, 0x0202)
        p.text('ESCS POS Works!')
        return True 
    except Exception:
        return False  
    finally:
        if p:
            try:
                p.close()  
            except Exception:
                pass  


sio = socketio.Server(async_mode='eventlet', cors_allowed_origins='*')

states = ["disconnected", "connected", "reads", "write", "payment", "clean", "newer", "none"]
stateIndex = 0
lastCardUID = ''


def write(clf_obj, position, number, data):
    pass


def read(clf_obj, position, number):
    return []


def listenSocketIO():
    app = socketio.WSGIApp(sio)
    eventlet.wsgi.server(eventlet.listen(('', 3000)), app)


def listenSmartCard():
    global stateIndex, running, clf, lastCardUID
    
    # Inner helper function executed exactly when a card is touched to the reader
    def on_connect(tag):
        global stateIndex, lastCardUID
        try:
            # Safely fetch the UID string format (#01020304)
            cardUID = "#" + tag.identifier.hex().upper()
            print(f"Card scanned: {cardUID}")
            
            if lastCardUID != cardUID:
                if stateIndex != 4:  # not paid state
                    sio.emit('message', cardUID)
                    lastCardUID = cardUID
                elif stateIndex == 4:
                    sio.emit('paid', cardUID)
                    lastCardUID = cardUID
            else:
                print('uid same: ' + cardUID)
                
        except Exception as tag_err:
            print(f"Error parsing card data: {tag_err}")
            
        # Return True to exit the single connection loop and let eventlet sleep
        return True

    while running:
        try:
            # Reinitialize WinUSB handler if closed or disconnected
            if clf is None:
                print("Attempting to re-acquire WinUSB device...")
                clf = nfc.ContactlessFrontend('usb')
            
            # Using clf.connect is highly recommended for the ACR122U.
            # We set a 1-iteration attempt timeout so it doesn't freeze the Flet thread.
            clf.connect(
                rdwr={
                    'on-connect': on_connect,
                    'targets': ['106A', '106B']  # Scans standard Mifare and ISO14443 cards
                },
                terminate=lambda: not running,  # Safely aborts if app closes
                iterations=1,
                interval=0.1
            )
            
            # If no card was held over the reader during this cycle, clear the latch
            # This allows a card to be lifted and immediately tapped again
            if not clf.remote_connected:
                lastCardUID = ''

        except Exception as e:
            # Suppress standard timeout logs so your terminal remains clean
            if "timeout" not in str(e).lower():
                print(f"NFC Runtime error: {str(e)}")
                lastCardUID = ''
                if clf:
                    try:
                        clf.close()
                    except Exception:
                        pass
                clf = None  # Reset backend channel to trigger self-healing reconnect
            
        # Crucial eventlet frame step to allow socket.io traffic and Flet UI renders
        eventlet.sleep(0.3)


def main(page: ft.Page):
    global stateIndex
    global status_nfc_text, status_ecspos_text, status_app_text, state_text, message_text

    # Flet text components initialized gracefully to prevent crash during tail cut
    state_text = ft.Text("State: initial", color="white")
    message_text = ft.Text("", color="white")
    status_app_text = ft.Text("🌐 ❌")
    status_nfc_text = ft.Text("NFC ❌", color="red")
    status_ecspos_text = ft.Text("POS ❌", color="red")

    @sio.event
    def connect(sid, environ):
        global stateIndex, running

        running = True
        query_string = environ.get('QUERY_STRING', '')
        token = None

        if 'token=' in query_string:
            token = query_string.split('token=')[-1].split('&')[0]  

        if token not in VALID_TOKENS:
            print(f"Unauthorized connection attempt with token: {token}")
            change_app_text_stat(False)
            return False  

        stateIndex = 1
        sio.emit('connected', True)
        state_text.value = "State: connected"
        updateMessage('connected!')
        change_app_text_stat(True)
        print('connect ', sid)
        sio.start_background_task(listenSmartCard)

    @sio.on('change')
    def onChange(sid, data):
        global stateIndex, lastCardUID
        lastCardUID = ''
        currentState = data.split('!')
        stateIndex = states.index(currentState[0])
        updateMessage(states[stateIndex] + ' ready!')
        print(stateIndex)

    @sio.on('haspaid')
    def hasPaid(sid, data):
        p = None
        try:
            p = Usb(0x04b8, 0x0202)
            p.text('BTSTrans 4x4')
            p.text('\nNama: ' + getattr(data, 'name', str(data)))
            p.text('\nKTA: ' + getattr(data, 'kta', ''))
            p.text('\nTanggal: ' + strftime("%Y-%m-%d %H:%M:%S"))
            p.text('\nSaldo Awal: ' + getattr(data, 'saldoAwal', ''))
            p.text('\nBiaya: ' + getattr(data, 'cost', ''))
            p.text('\nSaldo Akhir: ' + getattr(data, 'saldo', ''))
            p.text('\nTerima Kasih')
            p.cut()
        except Exception as print_err:
            print(f"Printer error context: {print_err}")
        finally:
            updateMessage('info: ' + str(data) + '\n\nprint out success!')
            if p:
                try:
                    p.close()
                except Exception:
                    pass

    @sio.event
    def disconnect(sid):
        global stateIndex, running
        stateIndex = 0
        running = False  
        state_text.value = 'State: disconnected'
        updateMessage('disconected!')
        print('disconnect ', sid)

    def updateMessage(text):
        message_text.value = text
        page.update()

    def openSite(e):
        page.launch_url('https://bts-dev.web.app')

    def change_app_text_stat(isConnected):
        status_app_text.value = "🌐 ✅" if isConnected else "🌐 ❌"
        page.update()

    def check_nfc_status():
        global task_running
        try:
            connected = is_nfc_reader_connected()
            if connected:
                status_nfc_text.value = "NFC ✅"
                status_nfc_text.color = "white"
                task_running = True
            else:
                status_nfc_text.value = "NFC ❌"
                status_nfc_text.color = "red"
                task_running = False
        except Exception:
            status_nfc_text.value = "NFC ❌"
            status_nfc_text.color = "red"
            connected = False
        page.update()
        return connected

    def check_ecspos_status():
        connected = is_ecspos_connected()
        if connected:
            status_ecspos_text.value = "POS ✅"
            status_ecspos_text.color = "white"
        else:
            status_ecspos_text.value = "POS ❌"
            status_ecspos_text.color = "red"
        page.update()
        return connected

    # Setup the initial UI Layout for rendering context 
    page.title = "NFC WinUSB Node Service"
    page.add(
        ft.Row([status_app_text, status_nfc_text, status_ecspos_text]),
        state_text,
        message_text,
        ft.ElevatedButton("Open Dashboard Web", on_click=openSite)
    )

    # Initial explicit diagnostic check runs upon execution
    check_nfc_status()
    check_ecspos_status()


if __name__ == '__main__':
    # Initialize background process threads safely inside eventlet container hooks
    eventlet.spawn(listenSocketIO)
    ft.app(target=main)
