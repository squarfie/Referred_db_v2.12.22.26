(() => {
  const marker = "[[recommendation-table]]\n";
  const maxRows = 20;
  const maxColumns = 8;

  document.querySelectorAll("[data-recommendation-table-editor]").forEach(editor => {
    const text = editor.querySelector("textarea");
    if (!(text instanceof HTMLTextAreaElement) || text.disabled || text.readOnly) {
      editor.querySelector("[data-table-open]").hidden = true;
      return;
    }
    const find = name => editor.querySelector(`[data-table-${name}]`);
    const dialog = editor.querySelector("dialog");
    const open = find("open");
    const cells = find("cells");
    const preview = find("preview");
    const stored = document.createElement("input");
    stored.type = "hidden";
    stored.name = text.name;
    stored.value = text.value;
    text.removeAttribute("name");
    editor.before(stored);

    let saved = [];
    const offset = text.value.lastIndexOf(marker);
    if (offset === 0 || (offset > 0 && text.value.slice(0, offset).endsWith("\n\n"))) {
      try {
        const rows = JSON.parse(text.value.slice(offset + marker.length));
        if (Array.isArray(rows) && rows.length >= 2 && rows.length <= maxRows &&
            Array.isArray(rows[0]) && rows[0].length >= 1 && rows[0].length <= maxColumns &&
            rows.every(row => Array.isArray(row) && row.length === rows[0].length &&
              row.every(cell => typeof cell === "string"))) {
          saved = rows;
          text.value = text.value.slice(0, Math.max(0, offset - 2));
        }
      } catch (error) {
        if (!(error instanceof SyntaxError)) throw error;
      }
    }

    function sync() {
      const prose = text.value.trim() ? text.value + "\n\n" : "";
      stored.value = saved.length ? prose + marker + JSON.stringify(saved) : text.value;
    }

    function renderPreview() {
      preview.replaceChildren();
      open.textContent = saved.length ? "Edit recommendation table" : "Add recommendation table";
      if (!saved.length) return;
      const table = document.createElement("table");
      table.className = "recommendation-editor-preview";
      table.setAttribute("aria-label", "Recommendation table");
      saved.forEach((row, index) => {
        const section = index === 0 ? table.createTHead() : (table.tBodies[0] || table.createTBody());
        const line = section.insertRow();
        row.forEach(value => {
          const cell = document.createElement(index === 0 ? "th" : "td");
          if (index === 0) cell.scope = "col";
          cell.textContent = value;
          line.append(cell);
        });
      });
      preview.append(table);
    }

    function readGrid() {
      return Array.from(cells.rows, row => Array.from(row.querySelectorAll("input"), input => input.value));
    }

    function renderGrid(rows) {
      const width = rows[0].length;
      cells.replaceChildren();
      rows.forEach((row, rowIndex) => {
        const line = cells.insertRow();
        const controls = line.insertCell();
        row.forEach((value, columnIndex) => {
          const cell = line.insertCell();
          const input = document.createElement("input");
          input.type = "text";
          input.className = "form-control form-control-sm";
          input.value = value;
          input.setAttribute("aria-label", rowIndex ? `Row ${rowIndex}, column ${columnIndex + 1}` : `Heading ${columnIndex + 1}`);
          cell.append(input);
          if (rowIndex === 0 && width > 1) {
            cell.append(removeButton(`Remove column ${columnIndex + 1}`, () => {
              renderGrid(readGrid().map(values => values.filter((_, index) => index !== columnIndex)));
            }));
          }
        });
        if (rowIndex && rows.length > 2) {
          controls.append(removeButton(`Remove row ${rowIndex}`, () => {
            renderGrid(readGrid().filter((_, index) => index !== rowIndex));
          }));
        }
      });
      find("add-row").disabled = rows.length >= maxRows;
      find("add-column").disabled = width >= maxColumns;
    }

    function removeButton(label, action) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-outline-secondary btn-sm mt-1";
      button.textContent = "×";
      button.title = label;
      button.setAttribute("aria-label", label);
      button.addEventListener("click", action);
      return button;
    }

    open.addEventListener("click", () => {
      find("remove").hidden = !saved.length;
      renderGrid(saved.length ? saved : [["", "", ""], ["", "", ""]]);
      dialog.showModal();
    });
    dialog.querySelectorAll("[data-table-cancel]").forEach(button => {
      button.addEventListener("click", () => dialog.close());
    });
    find("add-row").addEventListener("click", () => {
      const rows = readGrid();
      renderGrid([...rows, rows[0].map(() => "")]);
      cells.lastElementChild.querySelector("input").focus();
    });
    find("add-column").addEventListener("click", () => {
      renderGrid(readGrid().map(row => [...row, ""]));
      cells.firstElementChild.querySelector("td:last-child input").focus();
    });
    function apply(rows) {
      saved = rows;
      sync();
      renderPreview();
      dialog.close();
      open.focus();
    }
    find("remove").addEventListener("click", () => apply([]));
    find("apply").addEventListener("click", () => {
      const rows = readGrid();
      if (rows.some(row => row.some(cell => cell.trim()))) apply(rows);
      else cells.querySelector("input").focus();
    });
    dialog.addEventListener("keydown", event => {
      if (event.key === "Enter" && event.target instanceof HTMLInputElement) event.preventDefault();
    });
    text.addEventListener("input", sync);
    text.form?.addEventListener("submit", sync);
    renderPreview();
  });
})();
