// Rooms: rectangles on a dot grid that items are kept in. Rectangles nest by position:
// one drawn or dropped fully inside another goes inside it, and moves with it.
// Viewing, rooms can be clicked and items put in them. Editing changes the rooms' layout and
// properties, and nothing is saved until Save.
$(function() {
  const CELL = 20;  // pixels per grid cell
  const PALETTE = ["#a5d6a7", "#fff59d", "#f8bbd0", "#90caf9", "#ffcc80", "#ce93d8", "#bcaaa4"];

  // Pixel art for each bucket style, in static/img/inventory-UI: a panel for the bucket and a slot
  // for each item, like a game inventory. The art is drawn at whole pixels without smoothing.
  const STYLES = {
    stone: {panel: "panel-stone.png", slot: "slot-stone.png", text: "#f4f4ee", shadow: "#202020"},
    iron: {panel: "panel-iron.png", slot: "slot-stone.png", text: "#f4f4ee", shadow: "#202020"},
    wood: {panel: "panel-wood.png", slot: "slot-wood.png", text: "#4a2c14", shadow: "#f8ead0"},
  };
  const EDGE = 8;  // art pixels at each side of a panel that keep their shape; the rest stretches
  const SLOT = 20;  // slot art is 20 x 20 art pixels
  const art = {};  // loaded images, by file name

  const $canvas = $("#rooms-canvas");
  const canvas = $canvas[0];
  const ctx = canvas.getContext("2d");
  const maxColumns = $canvas.data("max-columns");
  const maxRows = $canvas.data("max-rows");
  let columns = $canvas.data("columns");  // the grid size, saved for each user
  let rows = $canvas.data("rows");
  const layoutUrl = $canvas.data("layout-url");
  const listingUrl = $canvas.data("listing-url");

  let data = JSON.parse($("#rooms-data").text());
  let selectedId = $canvas.data("selected") || null;
  let editing = $canvas.data("editing") === true;
  let drawInside = false;
  let drag = null;  // {type: "draw" | "move" | "resize", ...}

  const ratio = window.devicePixelRatio || 1;
  const GRIP = 12;  // room in pixels past the grid for the grid's resize grip

  const artUrl = $canvas.data("art-url");
  new Set(Object.values(STYLES).flatMap(style => [style.panel, style.slot])).forEach(file => {
    const img = new Image();
    img.onload = () => {
      art[file] = img;
      render();
    };
    img.src = artUrl + file;
  });

  // Editing shows the whole grid. Viewing only needs room for the rooms, so the page
  // only scrolls when they don't fit.
  function sizeCanvas() {
    let width, height;
    if (editing) {
      width = columns * CELL + GRIP;
      height = rows * CELL + GRIP;
    } else {
      width = (Math.max(0, ...data.buckets.map(b => b.x + b.width)) + 1) * CELL;
      height = (Math.max(0, ...data.buckets.map(b => b.y + b.height)) + 1) * CELL;
    }
    canvas.width = width * ratio;  // sharp lines on high density screens
    canvas.height = height * ratio;
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.imageSmoothingEnabled = false;  // resizing the canvas resets this
  }

  // The grid can't shrink past the rooms on it
  function minGrid() {
    return {
      columns: Math.max(5, ...data.buckets.map(b => b.x + b.width)),
      rows: Math.max(5, ...data.buckets.map(b => b.y + b.height)),
    };
  }

  function setGrid(newColumns, newRows) {
    const min = minGrid();
    columns = clamp(Math.round(newColumns) || columns, min.columns, maxColumns);
    rows = clamp(Math.round(newRows) || rows, min.rows, maxRows);
    $("#grid-columns").val(columns);
    $("#grid-rows").val(rows);
    sizeCanvas();
  }

  function errorMessage(xhr) {
    return (xhr.responseJSON && xhr.responseJSON.error) || "Something went wrong. Please try again.";
  }

  // ---------- Buckets ----------

  function byId(id) {
    return data.buckets.find(b => b.id === id);
  }

  function childrenOf(id) {
    return data.buckets.filter(b => b.parent_id === id);
  }

  function descendantIds(id) {
    return childrenOf(id).flatMap(child => [child.id, ...descendantIds(child.id)]);
  }

  function depth(bucket) {
    let count = 0;
    for (let b = byId(bucket.parent_id); b && count < 50; b = byId(b.parent_id)) {
      count++;
    }
    return count;
  }

  function path(bucket) {
    const labels = [];
    for (let b = bucket; b && labels.length < 50; b = byId(b.parent_id)) {
      labels.unshift(b.label);
    }
    return labels.join(" > ");
  }

  function itemsIn(id) {
    return data.items.filter(item => item.bucket_id === id);
  }

  function totalItems(id) {
    return [id, ...descendantIds(id)].reduce((sum, bucketId) => sum + itemsIn(bucketId).length, 0);
  }

  function itemCount(count) {
    return count === 1 ? "1 item" : count + " items";
  }

  // Where a bucket is drawn, counting a move or resize that's under way
  function rectOf(bucket) {
    const rect = {x: bucket.x, y: bucket.y, width: bucket.width, height: bucket.height};
    if (drag && drag.type === "move" && drag.ids.includes(bucket.id)) {
      rect.x += drag.dx;
      rect.y += drag.dy;
    } else if (drag && drag.type === "resize" && drag.bucket.id === bucket.id) {
      rect.width = drag.width;
      rect.height = drag.height;
    }
    return rect;
  }

  function contains(outer, inner) {
    return inner.x >= outer.x && inner.y >= outer.y &&
      inner.x + inner.width <= outer.x + outer.width && inner.y + inner.height <= outer.y + outer.height;
  }

  // The smallest bucket that a rectangle fits inside, leaving out the ids given
  function containerFor(rect, skipIds) {
    let best = null;
    data.buckets.forEach(b => {
      if (!skipIds.includes(b.id) && contains(b, rect) && (!best || b.width * b.height < best.width * best.height)) {
        best = b;
      }
    });
    return best;
  }

  // The innermost bucket under a point
  function bucketAt(point) {
    let best = null;
    data.buckets.forEach(b => {
      const r = rectOf(b);
      const inside = point.x >= r.x && point.x <= r.x + r.width && point.y >= r.y && point.y <= r.y + r.height;
      if (inside && (!best || depth(b) >= depth(best))) {
        best = b;
      }
    });
    return best;
  }

  // ---------- Drawing ----------

  function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // The grid only shows while editing. Viewing leaves the background clear
    if (editing) {
      ctx.fillStyle = "#fbfbf8";
      ctx.fillRect(0, 0, columns * CELL, rows * CELL);
      ctx.fillStyle = "#9a9a90";
      for (let x = 0; x <= columns; x++) {
        for (let y = 0; y <= rows; y++) {
          ctx.beginPath();
          ctx.arc(x * CELL, y * CELL, 1.2, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      // The grip that resizes the grid, at its bottom right corner
      const gx = columns * CELL, gy = rows * CELL;
      ctx.fillStyle = drag && drag.type === "grid" ? "#1565c0" : "#6d6d64";
      ctx.beginPath();
      ctx.moveTo(gx + GRIP, gy - GRIP);
      ctx.lineTo(gx + GRIP, gy + GRIP);
      ctx.lineTo(gx - GRIP, gy + GRIP);
      ctx.fill();
    }

    // Outer buckets first, so the ones inside them are drawn on top
    data.buckets.slice().sort((a, b) => depth(a) - depth(b) || a.id - b.id).forEach(drawBucket);

    if (drag && drag.type === "draw") {
      const r = drawRect(drag);
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = "#222";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL);
      ctx.setLineDash([]);
    }
  }

  // Screen pixels for each art pixel: bigger art in bigger rooms, kept to whole device pixels
  function artScale(w, h) {
    return Math.max(1, Math.round((Math.min(w, h) >= 6 * CELL ? 2 : 1) * ratio)) / ratio;
  }

  // Nine-slice: the corners are drawn as they are, the edges stretch along their length, and the
  // middle is filled with the panel's plain center color so the art's cracks don't stretch
  function drawPanel(img, x, y, w, h, px) {
    const d = Math.min(EDGE * px, w / 2, h / 2);
    const sx = [0, EDGE, img.width - EDGE, img.width], dx = [x, x + d, x + w - d, x + w];
    const sy = [0, EDGE, img.height - EDGE, img.height], dy = [y, y + d, y + h - d, y + h];
    for (let i = 0; i < 3; i++) {
      for (let j = 0; j < 3; j++) {
        const middle = i === 1 && j === 1;
        ctx.drawImage(img, middle ? img.width / 2 : sx[i], middle ? img.height / 2 : sy[j],
          middle ? 1 : sx[i + 1] - sx[i], middle ? 1 : sy[j + 1] - sy[j],
          dx[i], dy[j], dx[i + 1] - dx[i], dy[j + 1] - dy[j]);
      }
    }
    return d;
  }

  // Outlined text, like an item count in a game
  function shadowText(text, x, y, color, shadow) {
    ctx.fillStyle = shadow;
    ctx.fillText(text, x + 1, y + 1);
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
  }

  // A slot for each item directly in the bucket, and empty slots for the rest of the space.
  // Items that don't fit are counted on the last slot.
  function drawSlots(bucket, style, left, top, right, bottom, px) {
    const img = art[style.slot];
    const size = SLOT * px, step = size + px;
    const columns = Math.floor((right - left + px) / step);
    const rows = Math.floor((bottom - top + px) / step);
    if (!img || columns < 1 || rows < 1) {
      return false;
    }
    const items = itemsIn(bucket.id);
    const slots = columns * rows;
    left += (right - left + px - columns * step) / 2;  // center the slots in the space
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (let n = 0; n < slots; n++) {
      const sx = left + (n % columns) * step, sy = top + Math.floor(n / columns) * step;
      ctx.drawImage(img, sx, sy, size, size);
      const item = items[n];
      if (!item) {
        continue;
      }
      const more = n === slots - 1 && items.length > slots;
      ctx.font = `bold ${px > 1 ? 18 : 11}px 'Share Tech Mono', monospace`;
      shadowText(more ? "+" + (items.length - n) : item.title.charAt(0).toUpperCase(),
        sx + size / 2, sy + size / 2, "#ffffff", "#1a1a1a");
      if (!more && item.quantity > 1 && px > 1) {  // small slots only have room for the letter
        ctx.font = `bold ${px > 1 ? 12 : 9}px 'Share Tech Mono', monospace`;
        ctx.textAlign = "right";
        ctx.textBaseline = "bottom";
        shadowText(String(item.quantity), sx + size - 2 * px, sy + size - px, "#ffffff", "#1a1a1a");
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
      }
    }
    return true;
  }

  function drawBucket(bucket) {
    const r = rectOf(bucket);
    const x = r.x * CELL, y = r.y * CELL, w = r.width * CELL, h = r.height * CELL;
    const selected = bucket.id === selectedId;
    const style = STYLES[bucket.style] || STYLES.stone;
    const px = artScale(w, h);

    const panel = art[style.panel];
    const d = panel ? drawPanel(panel, x, y, w, h, px) : 0;
    if (!panel) {
      ctx.fillStyle = "#555";
      ctx.fillRect(x, y, w, h);
    }

    ctx.save();
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.clip();
    // The bucket's color is a tag in front of its label
    const pad = Math.max(3, d / 2), tag = 8;
    ctx.fillStyle = style.shadow;
    ctx.fillRect(x + pad, y + pad + 2, tag + 2, tag + 2);
    ctx.fillStyle = bucket.color;
    ctx.fillRect(x + pad + 1, y + pad + 3, tag, tag);
    ctx.font = "bold 14px 'Share Tech', sans-serif";
    ctx.textBaseline = "top";
    shadowText(bucket.label.toUpperCase(), x + pad + tag + 6, y + pad, style.text, style.shadow);

    const labelBottom = y + pad + 18;
    const hasSlots = drawSlots(bucket, style, x + d, Math.max(labelBottom, y + d), x + w - d, y + h - d, px);
    const count = totalItems(bucket.id);
    if (!hasSlots && count && h >= 2 * CELL) {
      ctx.font = "12px 'Share Tech Mono', monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      shadowText(itemCount(count), x + w - pad, y + h - pad / 2, style.text, style.shadow);
    }
    ctx.restore();

    if (selected) {
      // A light highlight and outline, like a hovered inventory slot
      ctx.fillStyle = "rgba(255, 255, 255, 0.15)";
      ctx.fillRect(x, y, w, h);
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 2;
      ctx.strokeRect(x + 1, y + 1, w - 2, h - 2);
    }

    if (selected && editing) {
      ctx.fillStyle = "#1565c0";
      ctx.fillRect(x + w - 6, y + h - 6, 12, 12);
    }
  }

  // ---------- Mouse ----------

  function pointAt(e) {
    const box = canvas.getBoundingClientRect();
    return {x: (e.clientX - box.left) / CELL, y: (e.clientY - box.top) / CELL};
  }

  function clamp(value, min, max) {
    return Math.max(min, Math.min(max, value));
  }

  // Corners snap to the dots
  function corner(point) {
    return {x: clamp(Math.round(point.x), 0, columns), y: clamp(Math.round(point.y), 0, rows)};
  }

  function drawRect(draw) {
    return {
      x: Math.min(draw.start.x, draw.end.x), y: Math.min(draw.start.y, draw.end.y),
      width: Math.abs(draw.end.x - draw.start.x), height: Math.abs(draw.end.y - draw.start.y),
    };
  }

  function onHandle(point) {
    const b = byId(selectedId);
    return b && Math.abs(point.x - (b.x + b.width)) < 0.5 && Math.abs(point.y - (b.y + b.height)) < 0.5;
  }

  function onGridGrip(point) {
    return point.x > columns - 0.6 && point.y > rows - 0.6;
  }

  $canvas.on("mousedown", function(e) {
    if (e.button !== 0) {
      return;
    }
    e.preventDefault();
    canvas.focus({preventScroll: true});
    const point = pointAt(e);
    const bucket = bucketAt(point);

    if (!editing) {
      select(bucket ? bucket.id : null);
    } else if (onHandle(point)) {
      const b = byId(selectedId);
      drag = {type: "resize", bucket: b, width: b.width, height: b.height};
    } else if (onGridGrip(point)) {
      drag = {type: "grid"};
    } else if (bucket && !drawInside && !e.shiftKey) {
      select(bucket.id);
      drag = {type: "move", bucket: bucket, start: point, dx: 0, dy: 0, ids: [bucket.id, ...descendantIds(bucket.id)]};
    } else {
      drag = {type: "draw", point: point, start: corner(point), end: corner(point)};
    }
    render();
  });

  $canvas.on("mousemove", function(e) {
    if (drag) {
      return;  // the document handler below follows the drag
    }
    const point = pointAt(e);
    if (!editing) {
      canvas.style.cursor = bucketAt(point) ? "pointer" : "default";
    } else if (onHandle(point) || onGridGrip(point)) {
      canvas.style.cursor = "nwse-resize";
    } else if (bucketAt(point) && !drawInside && !e.shiftKey) {
      canvas.style.cursor = "move";
    } else {
      canvas.style.cursor = "crosshair";
    }
  });

  $(document).on("mousemove", function(e) {
    if (!drag) {
      return;
    }
    const point = pointAt(e);
    if (drag.type === "draw") {
      drag.end = corner(point);
    } else if (drag.type === "move") {
      const b = drag.bucket;
      drag.dx = clamp(Math.round(point.x - drag.start.x), -b.x, columns - b.x - b.width);
      drag.dy = clamp(Math.round(point.y - drag.start.y), -b.y, rows - b.y - b.height);
    } else if (drag.type === "grid") {
      setGrid(point.x, point.y);
      changed();
    } else {
      const b = drag.bucket;
      drag.width = clamp(Math.round(point.x) - b.x, 1, columns - b.x);
      drag.height = clamp(Math.round(point.y) - b.y, 1, rows - b.y);
    }
    render();
  });

  $(document).on("mouseup", function() {
    if (!drag) {
      return;
    }
    const finished = drag;
    drag = null;

    if (finished.type === "draw") {
      const rect = drawRect(finished);
      if (rect.width && rect.height) {
        addBucket(rect);
      } else {
        // A click without a drag selects what's under it, or nothing
        const clicked = bucketAt(finished.point);
        select(clicked ? clicked.id : null);
      }
    } else if (finished.type === "move" && (finished.dx || finished.dy)) {
      const b = finished.bucket;
      finished.ids.forEach(id => {
        byId(id).x += finished.dx;
        byId(id).y += finished.dy;
      });
      b.parent_id = parentIdFor(b, finished.ids);
      changed();
    } else if (finished.type === "resize" && (finished.width !== finished.bucket.width || finished.height !== finished.bucket.height)) {
      const b = finished.bucket;
      b.width = finished.width;
      b.height = finished.height;
      b.parent_id = parentIdFor(b, [b.id, ...descendantIds(b.id)]);
      changed();
    }
    render();
  });

  $canvas.on("keydown", function(e) {
    if ((e.key === "Delete" || e.key === "Backspace") && selectedId && editing) {
      e.preventDefault();
      deleteBucket();
    } else if (e.key === "Escape") {
      select(null);
    }
  });

  $("#draw-mode").on("click", function() {
    drawInside = !drawInside;
    $(this).attr("aria-pressed", drawInside).toggleClass("clicky-primary", drawInside)
      .toggleClass("clicky-secondary", !drawInside);
  });

  // ---------- Editing the layout ----------
  // Edits change data.buckets in the page only. Save sends the whole layout, Cancel puts back savedBuckets.

  let savedBuckets = null;
  let savedGrid = null;
  let nextNewId = -1;  // new buckets get negative ids until they are saved

  function copy(buckets) {
    return buckets.map(b => ({...b}));
  }

  function hasChanges() {
    return editing && (JSON.stringify(data.buckets) !== JSON.stringify(savedBuckets) ||
      columns !== savedGrid.columns || rows !== savedGrid.rows);
  }

  function changed() {
    $("#save-rooms").text(hasChanges() ? "Save changes" : "Save");
  }

  function parentIdFor(bucket, skipIds) {
    const parent = containerFor(bucket, skipIds);
    return parent ? parent.id : null;
  }

  function addBucket(rect) {
    const parent = containerFor(rect, []);
    const bucket = {
      id: nextNewId--, label: parent ? "New space" : "New room",
      color: PALETTE[data.buckets.length % PALETTE.length], style: parent ? parent.style : "stone",
      ...rect, parent_id: parent ? parent.id : null,
    };
    data.buckets.push(bucket);
    changed();
    select(bucket.id);
    $("#bucket-label").trigger("focus").trigger("select");
  }

  // What was inside moves up to its parent, as the server does with items when this is saved
  function deleteBucket() {
    const bucket = byId(selectedId);
    childrenOf(bucket.id).forEach(child => {
      child.parent_id = bucket.parent_id;
    });
    data.buckets = data.buckets.filter(b => b !== bucket);
    changed();
    select(bucket.parent_id);
  }

  let fitGrid = !$canvas.data("grid-saved");

  function setEditing(on) {
    editing = on;
    $("#rooms-page").toggleClass("rooms-editing", on).toggleClass("rooms-viewing", !on);
    if (on && fitGrid) {
      // Until they pick a size, the grid is as wide as fits without scrolling
      fitGrid = false;
      setGrid(Math.floor(($(".rooms-scroll").width() - GRIP) / CELL), rows);
    }
    savedBuckets = on ? copy(data.buckets) : null;
    savedGrid = on ? {columns: columns, rows: rows} : null;
    drag = null;
    $("#grid-columns").val(columns);
    $("#grid-rows").val(rows);
    sizeCanvas();
    const url = new URL(window.location.href);
    if (on) {
      url.searchParams.set("edit", "1");
    } else {
      url.searchParams.delete("edit");
    }
    history.replaceState(null, "", url);
    changed();
    render();
    showPanel();
  }

  $("#edit-rooms").on("click", () => setEditing(true));

  $("#grid-columns, #grid-rows").on("change", function() {
    setGrid(Number($("#grid-columns").val()), Number($("#grid-rows").val()));
    changed();
    render();
  });

  $("#cancel-rooms").on("click", function() {
    if (hasChanges() && !confirm("Throw away the changes to your rooms?")) {
      return;
    }
    data.buckets = savedBuckets;
    columns = savedGrid.columns;
    rows = savedGrid.rows;
    if (!byId(selectedId)) {
      selectedId = null;
    }
    setEditing(false);
  });

  $("#save-rooms").on("click", function() {
    const $buttons = $("#save-rooms, #cancel-rooms").prop("disabled", true);
    $.ajax({
      url: layoutUrl, method: "POST", contentType: "application/json",
      data: JSON.stringify({columns: columns, rows: rows, buckets: data.buckets}),
    })
      .done(response => {
        // New buckets have their real ids now, so select by position instead
        const selected = byId(selectedId);
        data = {buckets: response.buckets, items: response.items};
        columns = response.columns;
        rows = response.rows;
        const match = selected && data.buckets.find(b => b.x === selected.x && b.y === selected.y &&
          b.width === selected.width && b.height === selected.height);
        selectedId = match ? match.id : null;
        setEditing(false);
      })
      .fail(xhr => addFlashMessage("danger", errorMessage(xhr)))
      .always(() => $buttons.prop("disabled", false));
  });

  window.addEventListener("beforeunload", function(e) {
    if (hasChanges()) {
      e.preventDefault();
    }
  });

  // ---------- Items, on the view page ----------

  function moveItem(itemId, bucketId) {
    $.post(`${listingUrl}/${itemId}/bucket`, {bucket_id: bucketId || ""})
      .done(response => {
        data = {buckets: response.buckets, items: response.items};
        render();
        showPanel();
      })
      .fail(xhr => addFlashMessage("danger", errorMessage(xhr)));
  }

  // Items in the side panel can be dragged onto a room
  $(".rooms-panel").on("dragstart", "li[data-item]", function(e) {
    e.originalEvent.dataTransfer.setData("text/plain", $(this).attr("data-item"));
    e.originalEvent.dataTransfer.effectAllowed = "move";
  });

  $canvas.on("dragover", function(e) {
    if (!editing && bucketAt(pointAt(e.originalEvent))) {
      e.preventDefault();
    }
  }).on("drop", function(e) {
    e.preventDefault();
    const bucket = bucketAt(pointAt(e.originalEvent));
    const itemId = e.originalEvent.dataTransfer.getData("text/plain");
    if (bucket && itemId) {
      select(bucket.id);
      moveItem(itemId, bucket.id);
    }
  });

  $("#bucket-items").on("click", ".js-remove-item", function() {
    moveItem($(this).data("id"), null);
  });

  $("#add-item").on("click", function() {
    const id = $("#add-item-select").val();
    if (id) {
      moveItem(id, selectedId);
    }
  });

  $("#new-item").on("click", function() {
    window.location.href = $canvas.data("new-listing-url") + "?bucket_id=" + selectedId;
  });

  // ---------- Side panel ----------

  function select(id) {
    selectedId = id;
    render();
    showPanel();
  }

  function itemRow(item, removable) {
    const $li = $("<li>", {"data-item": item.id, draggable: !editing});
    $("<a>", {href: `${listingUrl}/${item.id}`}).text(item.title).appendTo($li);
    $("<small>").text(` ${item.quantity} on hand`).appendTo($li);
    if (removable) {
      $("<button>", {type: "button", class: "clicky-secondary btn-small js-remove-item", title: "Take out of this bucket"})
        .text("Remove").data("id", item.id).appendTo($li);
    }
    return $li;
  }

  function showPanel() {
    const bucket = byId(selectedId);
    $("#rooms-overview").prop("hidden", !!bucket || editing);
    $("#bucket-editor").prop("hidden", !bucket);
    $("#edit-hint").prop("hidden", !!bucket || !editing);

    if (!bucket) {
      const loose = itemsIn(null);
      $("#unassigned-items").empty().append(loose.length
        ? loose.map(item => itemRow(item, false))
        : $("<li class='empty-state'>").text("Every item is in a room."));
      return;
    }

    $("#bucket-path").text(path(bucket));
    if (!$("#bucket-label").is(":focus")) {
      $("#bucket-label").val(bucket.label);
    }
    $("#bucket-color").val(bucket.color);
    $(".swatch").removeClass("selected").filter(`[data-color="${bucket.color}"]`).addClass("selected");
    $(".style-pick").removeClass("selected").attr("aria-pressed", false)
      .filter(`[data-style="${bucket.style}"]`).addClass("selected").attr("aria-pressed", true);

    const children = childrenOf(bucket.id);
    $("#bucket-children").empty().append(children.length
      ? children.map(child => $("<li>").append(
          $("<a>", {href: "#", class: "js-select-bucket"}).text(child.label).data("id", child.id),
          $("<small>").text(editing ? "" : " " + itemCount(totalItems(child.id)))))
      : $("<li class='empty-state'>").text(editing ? "Nothing yet. Draw inside it with Shift." : "Nothing inside it."));

    if (editing) {
      return;
    }
    const items = itemsIn(bucket.id);
    $("#bucket-items").empty().append(items.length
      ? items.map(item => itemRow(item, true))
      : $("<li class='empty-state'>").text("No items here yet. Drag one here or add it below."));

    const $select = $("#add-item-select").empty().append($("<option>", {value: ""}).text("add or move an item..."));
    data.items.filter(item => item.bucket_id !== bucket.id).forEach(item => {
      const from = item.bucket_id ? ` (in ${byId(item.bucket_id).label})` : "";
      $("<option>", {value: item.id}).text(item.title + from).appendTo($select);
    });
  }

  $("#bucket-label").on("input", function() {
    const label = $(this).val().trim();
    if (label) {
      byId(selectedId).label = label;
      $("#bucket-path").text(path(byId(selectedId)));
      changed();
      render();
    }
  }).on("keydown", function(e) {
    if (e.key === "Enter") {
      $(this).trigger("blur");
    }
  });

  function setColor(color) {
    byId(selectedId).color = color;
    changed();
    render();
    showPanel();
  }

  $("#bucket-color").on("input change", function() {
    setColor($(this).val());
  });

  $(".swatch").on("click", function() {
    setColor($(this).data("color"));
  });

  $(".style-pick").on("click", function() {
    byId(selectedId).style = $(this).data("style");
    changed();
    render();
    showPanel();
  });

  $("#bucket-children").on("click", ".js-select-bucket", function(e) {
    e.preventDefault();
    select($(this).data("id"));
  });

  $("#delete-bucket").on("click", deleteBucket);

  setEditing(editing);
  if (byId(selectedId)) {
    const b = byId(selectedId);
    $(".rooms-scroll").scrollLeft(b.x * CELL - 40).scrollTop(b.y * CELL - 40);
  }
});
