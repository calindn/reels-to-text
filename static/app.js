const form = document.querySelector("#reelForm");
const urlInput = document.querySelector("#url");
const statusBox = document.querySelector("#status");
const preview = document.querySelector("#preview");
const downloadLink = document.querySelector("#downloadLink");
const transcriptList = document.querySelector("#transcriptList");
const refreshButton = document.querySelector("#refreshButton");

let activePoll = null;

function setStatus(message, isError = false) {
  if (typeof message === "string") {
    statusBox.textContent = message;
  } else if (Array.isArray(message)) {
    statusBox.textContent = message.map((item) => item.msg || JSON.stringify(item)).join(" ");
  } else if (message && typeof message === "object") {
    statusBox.textContent = message.detail || message.msg || JSON.stringify(message);
  } else {
    statusBox.textContent = "Something went wrong.";
  }
  statusBox.classList.toggle("error", isError);
}

function setBusy(isBusy) {
  form.querySelector("button").disabled = isBusy;
  urlInput.disabled = isBusy;
}

async function refreshTranscripts() {
  const response = await fetch("/transcripts");
  const data = await response.json();
  transcriptList.innerHTML = "";

  if (!data.files.length) {
    const empty = document.createElement("li");
    empty.textContent = "No saved transcripts yet.";
    transcriptList.append(empty);
    return;
  }

  for (const file of data.files) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    const meta = document.createElement("span");

    link.href = `/transcripts/${encodeURIComponent(file.name)}`;
    link.textContent = file.name;
    link.target = "_blank";
    meta.textContent = `${Math.ceil(file.size / 1024)} KB · ${file.created}`;

    item.append(link, meta);
    transcriptList.append(item);
  }
}

async function pollJob(jobId) {
  const response = await fetch(`/jobs/${jobId}`);
  const job = await response.json();

  setStatus(job.message || job.status, job.status === "error");

  if (job.status === "done") {
    clearInterval(activePoll);
    activePoll = null;
    setBusy(false);
    preview.textContent = job.preview || "Transcript saved.";
    downloadLink.href = `/transcripts/${encodeURIComponent(job.transcript)}`;
    downloadLink.classList.remove("hidden");
    await refreshTranscripts();
    return;
  }

  if (job.status === "error") {
    clearInterval(activePoll);
    activePoll = null;
    setBusy(false);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearInterval(activePoll);
  const body = new FormData(form);

  downloadLink.classList.add("hidden");
  preview.textContent = "Working...";
  setBusy(true);
  setStatus("Starting...");

  const response = await fetch("/transcribe", { method: "POST", body });

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    setStatus(data.detail || "Could not start transcription.", true);
    setBusy(false);
    return;
  }

  const data = await response.json();
  activePoll = setInterval(() => pollJob(data.job_id), 1600);
  await pollJob(data.job_id);
});

refreshButton.addEventListener("click", refreshTranscripts);
refreshTranscripts();
