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
clf = None  # Global ContactlessFrontend handle instead of py122u reader

# ---------------------------------------------------------------------------
# REFACTOR: WinUSB / nfcpy Hardware Lifecycle Management
# ---------------------------------------------------------------------------
def is_nfc_reader_connected():
    global clf
    try:
        if clf is None:
            # Open direct raw communication using the local WinUSB device backend
            clf = nfc.ContactlessFrontend('usb')
        else:
            # Active probe: ensure internal USB file descriptor handles are still valid
            if not clf.device:
                raise Exception("Device detached")
        return True
    except Exception:
        if clf:
            try:
                clf.close()
            except Exception:
                pass
        clf = None  # Force full re-creation next iteration if unplugged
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
    """
    Placeholder for target memory block manipulation if required by endpoints.
    Note: Memory writing in nfcpy requires interacting with native tag object targets.
    """
    pass


def read(clf_obj, position, number):
    """
    Placeholder for structural data byte array returns.
    """
    return []


def listenSocketIO():
    app = socketio.WSGIApp(sio)
    eventlet.wsgi.server(eventlet.listen(('', 3000)), app)


def listenSmartCard():
    global stateIndex, running, clf, lastCardUID
    
    while running:
        try:
            # Ensure raw device engine is alive
            if clf is None:
                clf = nfc.ContactlessFrontend('usb')
            
            # Non-blocking scan profile targeting common card standard technologies (Type A & B MIFARE/ISO14443)
            # We set local timeout targets so it yields execution cleanly to eventlet loops
            target = clf.sense(nfc.clf.RemoteTarget('106A'), nfc.clf.RemoteTarget('106B'), timeout=0.2)
            
            if target is not None:
                # Resolve the physical target configuration into a readable Tag framework instance
                tag = nfc.tag.activate(clf, target)
                
                # Fetch UID hex bytes natively, structure formatting matching original output (#01020304)
                cardUID = "#" + tag.identifier.hex().upper()
                print(cardUID)
                
                if lastCardUID != cardUID:
                    if stateIndex != 4:  # not paid state
                        sio.emit('message', cardUID)
                        lastCardUID = cardUID
                    elif stateIndex == 4:
                        sio.emit('paid', cardUID)
                        lastCardUID = cardUID
                else:
                    print('uid same: ' + cardUID)
            else:
                # No card sitting on reader right now, clear the cache latch to allow tap transitions
                lastCardUID = ''

        except Exception as e:
            lastCardUID = ''
            print(f"NFC Error Loop context: {str(e)}")
            if clf:
                try:
                    clf.close()
                except Exception:
                    pass
            clf = None  # Clear state so system attempts recovery reconnect next iteration

        eventlet.sleep(0.5)


def main(page: ft.Page):
    global stateIndex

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
