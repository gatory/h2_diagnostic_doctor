import foxglove, time
foxglove.start_server(port=8766)

while(True):
    foxglove.log("/hello", {"t": time.time()})
    time.sleep(0.1)
