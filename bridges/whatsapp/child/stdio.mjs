// Imported first by wa.mjs: stdout is the JSON-RPC stream (bridges/rpc.py),
// so console.log/info/debug, which Node writes to stdout, go to stderr.
// libsignal, under Baileys, logs "Closing session" and the like with
// console.info (#3697). wa.mjs writes stdout only with process.stdout.write.
console.log = console.info = console.debug = console.error;
