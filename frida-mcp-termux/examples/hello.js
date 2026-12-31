// Contoh hook minimal untuk frida_session_load_file / frida_eval.
// Kirim info proses lewat send() — pesannya muncul di field `messages`.

send({
  event: "hello",
  pid: Process.id,
  arch: Process.arch,
  platform: Process.platform,
  pageSize: Process.pageSize,
});

// Java bridge hanya ada di aplikasi Android (bukan di proses Termux/Linux polos).
if (Java.available) {
  send({ event: "java-available", vm: Java.vm.getSystemClassLoader() ? "android" : "unknown" });
} else {
  send({ event: "java-unavailable", note: "proses ini bukan aplikasi Android yang terinstrumentasi Java" });
}

rpc.exports = {
  ping: function () {
    return "pong";
  },
  info: function () {
    return { pid: Process.id, arch: Process.arch, platform: Process.platform };
  },
};
