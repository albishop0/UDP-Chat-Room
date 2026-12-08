
import socket
import threading
import msvcrt
import time
import queue
import sounddevice as sd
import numpy as np

SERVER_IP = "0.0.0.0"
SERVER_PORT = 50000

SAMPLE_RATE = 48000
BLOCK_SIZE = 960

server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server_socket.bind((SERVER_IP, SERVER_PORT))
server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1048576)

client_address = None
address_lock = threading.Lock()
display_lock = threading.Lock()

audio_queue = queue.Queue(maxsize=30)

typed_text = ""
running = True


def get_local_ip():
    temp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        temp_socket.connect(("8.8.8.8", 80))
        ip_address = temp_socket.getsockname()[0]
    except OSError:
        ip_address = "127.0.0.1"
    finally:
        temp_socket.close()

    return ip_address


def receive_messages():
    global client_address

    while running:
        try:
            packet, address = server_socket.recvfrom(4096)

            if packet == b"J":
                with address_lock:
                    client_address = address

                with display_lock:
                    print(f"\nClient connected: {address}")
                    print("You: " + typed_text, end="", flush=True)

                continue

            with address_lock:
                destination = client_address

            if address != destination:
                continue

            if packet.startswith(b"T"):
                message = packet[1:].decode("utf-8")

                with display_lock:
                    print("\nClient: " + message)
                    print("You: " + typed_text, end="", flush=True)

            elif packet.startswith(b"A"):
                audio_data = packet[1:]

                if len(audio_data) % 2 == 0:
                    try:
                        audio_queue.put_nowait(audio_data)
                    except queue.Full:
                        try:
                            audio_queue.get_nowait()
                        except queue.Empty:
                            pass

                        try:
                            audio_queue.put_nowait(audio_data)
                        except queue.Full:
                            pass

        except OSError:
            break


def audio_callback(indata, outdata, frames, time_info, status):

    outdata.fill(0)

    if not running:
        return

    # Send microphone audio to the client
    with address_lock:
        destination = client_address

    if destination is not None:
        try:
            server_socket.sendto(
                b"A" + indata.tobytes(),
                destination
            )
        except OSError:
            pass

    # Play incoming audio from the client
    try:
        audio_data = audio_queue.get_nowait()
        audio_samples = np.frombuffer(audio_data, dtype=np.int16)

        count = min(frames, len(audio_samples))
        outdata[:count, 0] = audio_samples[:count]

    except queue.Empty:
        pass


def read_input():
    global typed_text, running

    print("You: ", end="", flush=True)

    while running:

        if msvcrt.kbhit():
            key = msvcrt.getwch()

            with display_lock:

                if key == "\r":
                    message = typed_text
                    typed_text = ""

                    print()

                    if message:
                        with address_lock:
                            destination = client_address

                        if destination is None:
                            print("No client connected yet.")
                        else:
                            server_socket.sendto(
                                b"T" + message.encode("utf-8"),
                                destination
                            )

                        if message.lower() == "/quit":
                            running = False
                            print("Closing server...")
                            break

                    if running:
                        print("You: ", end="", flush=True)

                elif key == "\b":
                    if typed_text:
                        typed_text = typed_text[:-1]
                        print("\b \b", end="", flush=True)

                elif key.isprintable():
                    typed_text += key
                    print(key, end="", flush=True)

        time.sleep(0.01)


print("UDP CHAT SERVER")
print("---------------------------")
print("Server IP Address:", get_local_ip())
print("Server Port:", SERVER_PORT)
print("Waiting for a client...")
print("---------------------------")

audio_stream = sd.Stream(
    samplerate=SAMPLE_RATE,
    blocksize=BLOCK_SIZE,
    channels=1,
    dtype="int16",
    callback=audio_callback
)

audio_stream.start()

receive_thread = threading.Thread(
    target=receive_messages,
    daemon=True
)

receive_thread.start()

try:
    read_input()

except KeyboardInterrupt:
    print("\nServer shutting down.")

finally:
    running = False
    audio_stream.stop()
    audio_stream.close()
    server_socket.close()
