(() => {
  const section = document.getElementById("accessioning");
  const summary = document.querySelector("#receiving-summary form");
  const feedback = document.getElementById("accession-count-feedback");
  if (!section || !summary || !feedback) return;

  const received = summary.elements.namedItem("total_isolates_received");
  const accepted = summary.elements.namedItem("isolates_accepted");
  const rejected = summary.elements.namedItem("isolates_rejected");
  const summaryFeedback = document.createElement("div");
  summaryFeedback.id = "receiving-count-feedback";
  summaryFeedback.className = "text-danger small mt-1";
  summaryFeedback.setAttribute("aria-live", "polite");
  received.after(summaryFeedback);

  function highlight(input, messageId, invalid) {
    input.classList.toggle("is-invalid", invalid);
    const descriptions = new Set((input.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean));
    if (invalid) {
      descriptions.add(messageId);
      input.setAttribute("aria-invalid", "true");
    } else {
      descriptions.delete(messageId);
      input.removeAttribute("aria-invalid");
    }
    if (descriptions.size) input.setAttribute("aria-describedby", [...descriptions].join(" "));
    else input.removeAttribute("aria-describedby");
  }

  let activeRange;
  function checkRange(form) {
    const start = form.elements.namedItem("start_number");
    const end = form.elements.namedItem("end_number");
    if (!start || !end) return false;
    if (activeRange && activeRange !== end) highlight(activeRange, feedback.id, false);
    activeRange = end;

    const count = +section.dataset.assigned - +form.dataset.rangeSize
      + end.valueAsNumber - start.valueAsNumber + 1;
    const exceedsAccepted = start.validity.valid && end.validity.valid
      && end.valueAsNumber >= start.valueAsNumber && count > +section.dataset.accepted;
    feedback.hidden = !exceedsAccepted;
    highlight(end, feedback.id, exceedsAccepted);
    highlight(accepted, feedback.id, exceedsAccepted);
    const needsReceived = exceedsAccepted && count + +section.dataset.rejected > +section.dataset.received;
    highlight(received, summaryFeedback.id, false);
    highlight(received, feedback.id, needsReceived);
    summaryFeedback.textContent = "";
    if (exceedsAccepted) {
      feedback.querySelector("span").textContent =
        `This change would assign ${count} isolates. Only ${section.dataset.accepted} are currently accepted. Reduce the range or correct and save the highlighted totals in Step 1 first.`;
    }
    return exceedsAccepted;
  }

  section.addEventListener("input", event => {
    const {form, name} = event.target;
    if (form?.hasAttribute("data-range-size") && ["start_number", "end_number"].includes(name)) checkRange(form);
  });
  section.addEventListener("submit", event => {
    if (event.target.hasAttribute("data-range-size") && checkRange(event.target)) {
      event.preventDefault();
      activeRange.focus();
    }
  });

  summary.addEventListener("input", event => {
    if (![received, accepted, rejected].includes(event.target)) return;
    const decided = accepted.valueAsNumber + rejected.valueAsNumber;
    const mismatch = Number.isFinite(decided) && Number.isFinite(received.valueAsNumber)
      && decided !== received.valueAsNumber;
    if (activeRange) {
      highlight(activeRange, feedback.id, false);
      activeRange = null;
      highlight(accepted, feedback.id, false);
      highlight(received, feedback.id, false);
      feedback.hidden = true;
    }
    highlight(received, summaryFeedback.id, mismatch);
    summaryFeedback.textContent = mismatch
      ? `Accepted plus rejected equals ${decided}. Review Total # of isolates received or correct the accepted and rejected counts.`
      : "";
  });
})();
