"""
Standalone ACR122U diagnostic script.
Run this directly (no Flet, no socketio, no printer) to isolate exactly
where the failure happens: reader detection, PC/SC connect, or card read.
"""
import time

print("=" * 60)
print("STEP 1: Low-level pyscard reader detection (PC/SC layer)")
print("=" * 60)
try:
    from smartcard.System import readers
    detected = readers()
    print(f"Readers found: {detected}")
    if not detected:
        print("❌ PC/SC sees NO readers at all.")
        print("   -> This means Windows Smart Card service or driver")
        print("      binding is the problem, not your Python code.")
    else:
        print("✅ PC/SC layer sees the reader correctly.")
except Exception as e:
    print(f"❌ pyscard/PC/SC layer threw an exception: {e!r}")

print()
print("=" * 60)
print("STEP 2: py122u library connect (what your app actually uses)")
print("=" * 60)
try:
    from py122u import nfc
    r = nfc.Reader()
    print(f"Reader object created: {r}")

    print("Attempting connect() WITHOUT requiring a card present...")
    try:
        r.connect()
        print("✅ connect() succeeded")
        try:
            r.disconnect()
            print("✅ disconnect() succeeded")
        except Exception as de:
            print(f"⚠️  disconnect() threw: {de!r}")
    except Exception as ce:
        err_text = str(ce)
        print(f"❌ connect() threw: {ce!r}")
        if "card" in err_text.lower() or "no smart card" in err_text.lower():
            print("   -> Looks like a 'no card present' error.")
            print("      This is NORMAL if no card was tapped on the reader.")
            print("      Try again WITH a card physically on the reader.")
        else:
            print("   -> This does NOT look like a simple 'no card' error.")
            print("      This may be a real USB/driver/power issue on this port.")

except Exception as e:
    print(f"❌ Failed to even create nfc.Reader(): {e!r}")

print()
print("=" * 60)
print("STEP 3: Live polling loop (tap a card now, Ctrl+C to stop)")
print("=" * 60)
try:
    from py122u import nfc
    from smartcard.util import toHexString
    r = nfc.Reader()
    print("Polling for 15 seconds... place a card on the reader.")
    start = time.time()
    while time.time() - start < 15:
        try:
            r.connect()
            uid = "#" + toHexString(r.get_uid()).replace(" ", "")
            print(f"🔥 Card detected! UID: {uid}")
            r.disconnect()
            break
        except Exception as e:
            pass  # expected while no card present
        time.sleep(0.4)
    else:
        print("⚠️  No card was detected in 15 seconds.")
        print("   If you DID tap a card and still see this, that's the real bug.")
except Exception as e:
    print(f"❌ Polling loop crashed: {e!r}")

print()
print("Diagnostic complete.")
