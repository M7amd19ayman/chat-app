// The ONLY file that talks to the network.
// app.js uses: transport.connect(), transport.send(obj), and 3 callbacks.

const transport = {
  ws: null,
  retry: 0,
  onStatus: () => {},   // "online" | "connecting" | "offline"
  onOpen: () => {},     // fired after every (re)connect -> app identifies itself again
  onMessage: () => {},  // receives a parsed JSON object

  connect() {
    this.onStatus("connecting");
    // location.host = the address the phone typed -> nothing to configure
    this.ws = new WebSocket(`ws://${location.host}/ws`);

    this.ws.onopen = () => {
      this.retry = 0;
      this.onStatus("online");
      this.onOpen();
    };
    this.ws.onmessage = (e) => {
      try { this.onMessage(JSON.parse(e.data)); } catch (err) { console.error("bad frame", err); }
    };
    this.ws.onclose = () => {
      this.onStatus("offline");
      const wait = Math.min(500 * 2 ** this.retry++, 5000);   // 0.5s, 1s, 2s ... max 5s
      setTimeout(() => this.connect(), wait);
    };
    this.ws.onerror = () => this.ws.close();
  },

  send(obj) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj));   // JSON escapes quotes, \n, Arabic safely
      return true;
    }
    return false;
  },
};

// Phones can silently kill sockets when the screen sleeps: reconnect on wake-up
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && transport.ws && transport.ws.readyState !== WebSocket.OPEN) {
    transport.ws.close();
  }
});
