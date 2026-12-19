// Rooms: rectangles on a dot grid that items are kept in. Rectangles nest by position:
// one drawn or dropped fully inside another goes inside it, and moves with it.
$(function() {
  const CELL = 20;  // pixels per grid cell
  const PALETTE = ["#a5d6a7", "#fff59d", "#f8bbd0", "#90caf9", "#ffcc80", "#ce93d8", "#bcaaa4"];

  const $canvas = $("#rooms-canvas");
  const canvas = $canvas[0];
  const ctx = canvas.getContext("2d");
  const columns = $canvas.data("columns");
  const rows = $canvas.data("rows");
  const bucketUrl = $canvas.data("bucket-url");
  const listingUrl = $canvas.data("listing-url");

  let data = JSON.parse($("#rooms-data").text());
  let selectedId = $canvas.data("selected") || null;
  let drawInside = false;
  let drag = null;  // {type: "draw" | "move" | "resize", ...}

  // Sharp lines on high density screens
  const ratio = window.devicePixelRatio || 1;
  canvas.width = columns * CELL * ratio;
  canvas.height = rows * CELL * ratio;
  canvas.style.width = columns * CELL + "px";
  canvas.style.height = rows * CELL + "px";
  ctx.scale(ratio, ratio);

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
    ctx.clearRect(0, 0, columns * CELL, rows * CELL);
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

  function drawBucket(bucket) {
    const r = rectOf(bucket);
    const x = r.x * CELL, y = r.y * CELL, w = r.width * CELL, h = r.height * CELL;
    const selected = bucket.id === selectedId;

    ctx.fillStyle = bucket.color;
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = selected ? "#1565c0" : "#222";
    ctx.lineWidth = selected ? 4 : 2.5;
    ctx.strokeRect(x, y, w, h);

    ctx.save();
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.clip();
    ctx.fillStyle = "#222";
    ctx.font = "bold 14px 'Share Tech', sans-serif";
    ctx.textBaseline = "top";
    ctx.fillText(bucket.label.toUpperCase(), x + 5, y + 4);
    const count = totalItems(bucket.id);
    if (count && h >= 2 * CELL) {
      ctx.font = "12px 'Share Tech Mono', monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillText(itemCount(count), x + w - 5, y + h - 3);
    }
    ctx.restore();

    if (selected) {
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

  $canvas.on("mousedown", function(e) {
    if (e.button !== 0) {
      return;
    }
    e.preventDefault();
    canvas.focus({preventScroll: true});
    const point = pointAt(e);
    const bucket = bucketAt(point);

    if (onHandle(point)) {
      const b = byId(selectedId);
      drag = {type: "resize", bucket: b, width: b.width, height: b.height};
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
    if (onHandle(point)) {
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
        createBucket(rect);
      } else {
        // A click without a drag selects what's under it, or nothing
        const clicked = bucketAt(finished.point);
        select(clicked ? clicked.id : null);
      }
    } else if (finished.type === "move" && (finished.dx || finished.dy)) {
      const b = finished.bucket;
      const rect = {x: b.x + finished.dx, y: b.y + finished.dy, width: b.width, height: b.height};
      saveBucket(b, {...rect, parent: containerFor(rect, finished.ids)});
    } else if (finished.type === "resize" && (finished.width !== finished.bucket.width || finished.height !== finished.bucket.height)) {
      const b = finished.bucket;
      const rect = {x: b.x, y: b.y, width: finished.width, height: finished.height};
      saveBucket(b, {...rect, parent: containerFor(rect, [b.id, ...descendantIds(b.id)])});
    }
    render();
  });

  $canvas.on("keydown", function(e) {
    if ((e.key === "Delete" || e.key === "Backspace") && selectedId) {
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

  // ---------- Saving ----------

  // The server sends back every bucket and item, since a move can shift the ones inside too
  function apply(response) {
    data = {buckets: response.buckets, items: response.items};
    if (!byId(selectedId)) {
      selectedId = null;
    }
    render();
    showPanel();
  }

  function fail(xhr) {
    addFlashMessage("danger", errorMessage(xhr));
    render();
  }

  function fields(bucket, changes) {
    const merged = {...bucket, ...changes};
    const parent = "parent" in changes ? changes.parent : byId(bucket.parent_id);
    return {
      label: merged.label, color: merged.color, x: merged.x, y: merged.y,
      width: merged.width, height: merged.height, parent_id: parent ? parent.id : "",
    };
  }

  function createBucket(rect) {
    const parent = containerFor(rect, []);
    const color = parent ? PALETTE[(data.buckets.length + 1) % PALETTE.length] : PALETTE[data.buckets.length % PALETTE.length];
    const bucket = {label: parent ? "New space" : "New room", color: color};
    $.post(bucketUrl, fields(bucket, {...rect, parent: parent}))
      .done(response => {
        selectedId = response.bucket.id;
        apply(response);
        $("#bucket-label").trigger("focus").trigger("select");
      })
      .fail(fail);
  }

  function saveBucket(bucket, changes) {
    $.post(`${bucketUrl}/${bucket.id}`, fields(bucket, changes)).done(apply).fail(fail);
  }

  function deleteBucket() {
    const bucket = byId(selectedId);
    const inside = descendantIds(bucket.id).length + itemsIn(bucket.id).length;
    const where = bucket.parent_id ? byId(bucket.parent_id).label : "no room";
    if (!confirm(`Delete ${bucket.label}?` + (inside ? ` What's inside it moves to ${where}.` : ""))) {
      return;
    }
    $.post(`${bucketUrl}/${bucket.id}/delete`)
      .done(response => {
        selectedId = bucket.parent_id;
        apply(response);
      })
      .fail(fail);
  }

  function moveItem(itemId, bucketId) {
    $.post(`${listingUrl}/${itemId}/bucket`, {bucket_id: bucketId || ""}).done(apply).fail(fail);
  }

  // ---------- Side panel ----------

  function select(id) {
    selectedId = id;
    render();
    showPanel();
  }

  function itemRow(item, removable) {
    const $li = $("<li>");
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
    $("#rooms-overview").prop("hidden", !!bucket);
    $("#bucket-editor").prop("hidden", !bucket);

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

    const children = childrenOf(bucket.id);
    $("#bucket-children").empty().append(children.length
      ? children.map(child => $("<li>").append(
          $("<a>", {href: "#", class: "js-select-bucket"}).text(child.label).data("id", child.id),
          $("<small>").text(" " + itemCount(totalItems(child.id)))))
      : $("<li class='empty-state'>").text("Nothing yet. Draw inside it with Shift."));

    const items = itemsIn(bucket.id);
    $("#bucket-items").empty().append(items.length
      ? items.map(item => itemRow(item, true))
      : $("<li class='empty-state'>").text("No items here yet."));

    const $select = $("#add-item-select").empty().append($("<option>", {value: ""}).text("add an item..."));
    data.items.filter(item => item.bucket_id !== bucket.id).forEach(item => {
      const from = item.bucket_id ? ` (in ${byId(item.bucket_id).label})` : "";
      $("<option>", {value: item.id}).text(item.title + from).appendTo($select);
    });
  }

  $("#bucket-label").on("change", function() {
    const label = $(this).val().trim();
    if (label) {
      saveBucket(byId(selectedId), {label: label});
    }
  }).on("keydown", function(e) {
    if (e.key === "Enter") {
      $(this).trigger("blur");
    }
  });

  function setColor(color) {
    const bucket = byId(selectedId);
    bucket.color = color;  // shown right away, saved below
    render();
    saveBucket(bucket, {color: color});
  }

  $("#bucket-color").on("change", function() {
    setColor($(this).val());
  });

  $(".swatch").on("click", function() {
    setColor($(this).data("color"));
  });

  $("#bucket-children").on("click", ".js-select-bucket", function(e) {
    e.preventDefault();
    select($(this).data("id"));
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

  $("#delete-bucket").on("click", deleteBucket);

  render();
  showPanel();
  if (byId(selectedId)) {
    const b = byId(selectedId);
    $(".rooms-scroll").scrollLeft(b.x * CELL - 40).scrollTop(b.y * CELL - 40);
  }
});
