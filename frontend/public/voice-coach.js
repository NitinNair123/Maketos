// Keep the 1.0.0 widget adapter isolated to this standalone page. The published
// build ignores baseUrl and sends its key to the signing endpoint via fetch.
// Replace only that request. No actual provider key is loaded in the browser.
(async () => {
  const status = document.getElementById("status");
  const root = document.getElementById("widget");
  const request = window.fetch.bind(window);
  const show = text => { status.textContent = text; };
  try {
    const access = await request("/api/system/status", {cache: "no-store"});
    if (access.status === 401) return show("Sign in to PitchCraft to start a voice session.");
    if (!access.ok) return show("Could not verify your access. Please reload.");
    const profile = await access.json();
    if (!profile.account?.permissions?.private_coaching) return show("Ask your admin to enable private coaching for this account.");
    if (!profile.providers_configured?.voice_widget) return show("Voice coaching is unavailable for this account. Please contact your admin.");
    if (!window.SarvamWidget) throw Error();
    if (!navigator.mediaDevices?.getUserMedia) return show("Open this page in a browser with microphone support.");
    // The SDK logs connection URLs and transcript events by default.
    console.log = console.debug = console.warn = console.error = () => {};
    let failure = "";
    // v1 signs before opening the microphone. Ask first so a denied request
    // cannot spend a turn. Hand the same stream to the SDK on this page.
    const devices = navigator.mediaDevices;
    const openMic = devices.getUserMedia.bind(devices);
    let mic;
    let pending;
    function release() {
      clearTimeout(pending);
      devices.getUserMedia = openMic;
      mic?.getTracks().forEach(track => track.stop());
      mic = undefined;
    }
    window.addEventListener("pagehide", release);
    window.fetch = async (input, options) => {
      const url = new URL(input instanceof Request ? input.url : input, location.href);
      if (url.origin !== "https://apps.sarvam.ai" ||
          url.pathname !== "/api/app-runtime/orgs/local/workspaces/local/apps/coach/url" ||
          options?.method !== "GET") throw Error("Unexpected widget request");
      failure = "";
      show("Waiting for microphone access…");
      try {
        mic = await openMic({audio:{echoCancellation:true, noiseSuppression:true, autoGainControl:true}});
        devices.getUserMedia = async constraints => {
          if (!constraints.audio || constraints.video || !mic?.active) throw Error("Microphone unavailable");
          devices.getUserMedia = openMic;
          return mic;
        };
        pending = setTimeout(release, 30000);
      } catch {
        release();
        failure = "Microphone unavailable. Check your device and site permissions, then try again.";
        throw Error(failure);
      }
      show("Connecting to your coach…");
      const res = await request("/api/voice-agents/widget/session", {method:"POST", cache:"no-store"});
      if (!res.ok) {
        failure = (await res.json().catch(() => ({}))).detail || "Could not open a session.";
        throw Error(failure);
      }
      return res;
    };
    window.SarvamWidget.init("widget", {
      appId:"coach", workspaceId:"local", orgId:"local", apiKey:"server-session",
      title:"PitchCraft coach", buttonText:"Start voice practice", buttonColor:"#095f70",
      onConnect: () => {
        clearTimeout(pending);
        show("Connected. Speak naturally, then pause for the coach.");
      },
      onDisconnect: () => {
        release();
        show("Session ended. You can start another drill.");
      },
      onError: () => {
        release();
        show(failure || "Check your microphone permission and connection, then try again.");
      }
    });
    // Open the card, never the microphone. Voice starts only on a user click.
    const observer = new MutationObserver(() => {
      const button = root.querySelector("button");
      if (!button) return;
      if (root.querySelectorAll("button").length === 1) {
        button.click();
        show("Ready. Allow microphone access when prompted.");
      } else {
        // The SDK's minimize button hides End Call while the mic stays live.
        button.style.display = "none";
        observer.disconnect();
      }
    });
    observer.observe(root, {childList:true, subtree:true});
  } catch {
    show("The voice widget could not load. Check your connection and reload the page.");
  }
})();
