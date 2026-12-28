// JXA. Address a process, never an application name shared with a test browser.
function choose(processes) {
  const visible = processes.filter(p => p.regular && p.command && Number.isFinite(p.started)
    && !/(^|\s)--(headless|user-data-dir|remote-debugging|enable-automation)/.test(p.command));
  visible.sort((a, b) => a.started - b.started);
  if (!processes.length) return "launch";
  if (!visible.length || (visible.length > 1 && visible[0].started === visible[1].started)) return "unknown";
  return processes.length === 1 ? "open" : String(visible[0].pid);
}

function send(pid, type, url) {
  const code = s => s.split("").reduce((n, c) => n * 256 + c.charCodeAt(0), 0);
  const D = $.NSAppleEventDescriptor;
  const event = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(
    code(url ? "GURL" : "misc"), code(type), D.descriptorWithProcessIdentifier(pid), -1, 0);
  if (url) event.setParamDescriptorForKeyword(D.descriptorWithString(url), code("----"));
  const error = Ref();
  event.sendEventWithOptionsTimeoutError(3, 10, error);
  if (error[0] && !error[0].isNil()) {
    if (Number(error[0].code) === -1743) { ObjC.import("stdlib"); $.exit(77); }
    throw Error("Browser unavailable");
  }
}

function run(args) {
  if (args[0] === "--choose") return choose(JSON.parse(args[1]));
  ObjC.import("AppKit");
  const shell = Object.assign(Application.currentApplication(), {includeStandardAdditions: true});
  const app = $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL($.NSURL.URLWithString("https://example.org/"));
  const id = $.NSBundle.bundleWithURL(app).bundleIdentifier;
  const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(id), processes = [];
  for (let i = 0; i < running.count; i++) {
    const one = running.objectAtIndex(i), pid = one.processIdentifier;
    const command = shell.doShellScript("/bin/ps -ww -o command= -p " + pid);
    processes.push({pid, command, regular: Number(one.activationPolicy) === 0,
      started: Number(one.launchDate.timeIntervalSince1970)});
  }
  const target = choose(processes);
  if (target === "unknown") throw Error("No identifiable personal browser");
  const url = ObjC.unwrap($.NSString.alloc.initWithDataEncoding(
    $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile, $.NSUTF8StringEncoding));
  if (target === "launch" || target === "open") {
    const task = $.NSTask.alloc.init;
    task.launchPath = "/usr/bin/open";
    const args = ["-a", ObjC.unwrap(app.path), url];
    task.arguments = target === "launch" ? ["-n"].concat(args) : args;
    task.launch;
    task.waitUntilExit;
    if (task.terminationStatus !== 0) throw Error("Cannot start browser");
  } else {
    send(Number(target), "actv");
    send(Number(target), "GURL", url);
  }
}
