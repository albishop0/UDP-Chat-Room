
import socket
import threading
import msvcrt
import time
import queue
import sounddevice as sd
import numpy as np

SERVER_IP = input("Enter Server IP Address: ")
SERVER_PORT = int(input("Enter Server Port: "))

SAMPLE_RATE = 48000
BLOCK_SIZE = 960

client_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client_socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1048576)

server_address = (SERVER_IP, SERVER_PORT)

client_socket.sendto(b"J", server_address)

print("\nConnected to the UDP chat server!")
print("Type /quit to exit.")
print("---------------------------")

display_lock = threading.Lock()
audio_queue = queue.Queue(maxsize=30)

typed_text = ""
running = True


def receive_messages():

    while running:
        try:
            packet, address = client_socket.recvfrom(4096)

            if address != server_address:
                continue

            if packet.startswith(b"T"):
                message = packet[1:].decode("utf-8")

                with display_lock:
                    print("\nServer: " + message)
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

    # Send microphone audio to the server
    try:
        client_socket.sendto(
            b"A" + indata.tobytes(),
            server_address
        )
    except OSError:
        pass

    # Play incoming audio from the server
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
                        client_socket.sendto(
                            b"T" + message.encode("utf-8"),
                            server_address
                        )

                        if message.lower() == "/quit":
                            running = False
                            print("Disconnecting...")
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
    print("\nClient shutting down...")

finally:
    running = False
    audio_stream.stop()
    audio_stream.close()
    client_socket.close()
