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
  const ICON = 32;  // container and item icons are 32 x 32
  const DEFAULT_ICON = $("#rooms-canvas").data("default-icon");
  const art = {};  // images by path under static/img/inventory-UI: null while loading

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

  // Viewing, rooms are drawn at 2 screen pixels per art pixel, rounded to whole device pixels
  const VIEW_PX = Math.max(1, Math.round(2 * ratio)) / ratio;

  // Pictures load the first time they're drawn, and everything is drawn again once one arrives
  const artUrl = $canvas.data("art-url");
  function image(path) {
    if (!(path in art)) {
      art[path] = null;
      const img = new Image();
      img.onload = () => {
        art[path] = img;
        render();
      };
      img.src = artUrl + path;
    }
    return art[path];
  }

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
    sizeCanvasTo(canvas, width, height);
  }

  function sizeCanvasTo(target, width, height) {
    target.width = width * ratio;  // sharp lines on high density screens
    target.height = height * ratio;
    target.style.width = width + "px";
    target.style.height = height + "px";
    const g = target.getContext("2d");
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.imageSmoothingEnabled = false;  // resizing a canvas resets this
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

  let hits = [];  // the filled slots on the rooms canvas: {x, y, size, item | bucket, more}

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

      // Every bucket where it is, outer ones first so the ones inside are drawn on top
      data.buckets.slice().sort((a, b) => depth(a) - depth(b) || a.id - b.id).forEach(drawEditBucket);
    } else {
      // Viewing shows the rooms. What's inside a room, items and containers, sits in its slots
      hits = [];
      data.buckets.filter(b => !b.parent_id).forEach(b => {
        const r = rectOf(b);
        drawRoom(ctx, b, r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL, VIEW_PX, hits);
        if (b.id === selectedId) {
          highlight(ctx, r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL);
        }
      });
      drawContainerWindow();
    }

    if (drag && drag.type === "draw") {
      const r = drawRect(drag);
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = "#222";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL);
      ctx.setLineDash([]);
    }
  }

  // Screen pixels for each art pixel while editing: bigger art in bigger rooms, kept to whole device pixels
  function artScale(w, h) {
    return Math.max(1, Math.round((Math.min(w, h) >= 6 * CELL ? 2 : 1) * ratio)) / ratio;
  }

  // An icon's size: a whole number of device pixels for each of its pixels, fitting in a slot
  function iconSize(px) {
    return ICON * Math.max(1, Math.floor(16 * px * ratio / ICON)) / ratio;
  }

  // Nine-slice: the corners are drawn as they are, the edges stretch along their length, and the
  // middle is filled with the panel's plain center color so the art's cracks don't stretch
  function drawPanel(g, img, x, y, w, h, px) {
    const d = Math.min(EDGE * px, w / 2, h / 2);
    const sx = [0, EDGE, img.width - EDGE, img.width], dx = [x, x + d, x + w - d, x + w];
    const sy = [0, EDGE, img.height - EDGE, img.height], dy = [y, y + d, y + h - d, y + h];
    for (let i = 0; i < 3; i++) {
      for (let j = 0; j < 3; j++) {
        const middle = i === 1 && j === 1;
        g.drawImage(img, middle ? img.width / 2 : sx[i], middle ? img.height / 2 : sy[j],
          middle ? 1 : sx[i + 1] - sx[i], middle ? 1 : sy[j + 1] - sy[j],
          dx[i], dy[j], dx[i + 1] - dx[i], dy[j + 1] - dy[j]);
      }
    }
    return d;
  }

  // Outlined text, like an item count in a game
  function shadowText(g, text, x, y, color, shadow) {
    g.fillStyle = shadow;
    g.fillText(text, x + 1, y + 1);
    g.fillStyle = color;
    g.fillText(text, x, y);
  }

  // A light highlight and white outline, like a hovered inventory slot
  function highlight(g, x, y, w, h) {
    g.fillStyle = "rgba(255, 255, 255, 0.15)";
    g.fillRect(x, y, w, h);
    g.strokeStyle = "#ffffff";
    g.lineWidth = 2;
    g.strokeRect(x + 1, y + 1, w - 2, h - 2);
  }

  const LABEL = 18;  // room for a label above the slots

  // A bucket's panel with its color tag and label. Returns the width of the panel's edge.
  function drawFrame(g, bucket, x, y, w, h, px) {
    const style = STYLES[bucket.style] || STYLES.stone;
    const panel = image(style.panel);
    const d = panel ? drawPanel(g, panel, x, y, w, h, px) : 0;
    if (!panel) {
      g.fillStyle = "#555";
      g.fillRect(x, y, w, h);
    }
    g.save();
    g.beginPath();
    g.rect(x, y, w, h);
    g.clip();
    // The bucket's color is a tag in front of its label
    const pad = Math.max(3, d / 2), tag = 8;
    g.fillStyle = style.shadow;
    g.fillRect(x + pad, y + pad + 2, tag + 2, tag + 2);
    g.fillStyle = bucket.color;
    g.fillRect(x + pad + 1, y + pad + 3, tag, tag);
    g.font = "bold 14px 'Share Tech', sans-serif";
    g.textAlign = "left";
    g.textBaseline = "top";
    shadowText(g, bucket.label.toUpperCase(), x + pad + tag + 6, y + pad, style.text, style.shadow);
    g.restore();
    return d;
  }

  // A room as an inventory: its containers, then its items, each in a slot, then empty slots.
  // What doesn't fit is counted on the last slot. Filled slots are added to slotHits for clicks.
  function drawRoom(g, bucket, x, y, w, h, px, slotHits) {
    const style = STYLES[bucket.style] || STYLES.stone;
    const d = drawFrame(g, bucket, x, y, w, h, px);
    const pad = Math.max(3, d / 2);
    const left = x + d, top = Math.max(y + pad + LABEL, y + d), right = x + w - d, bottom = y + h - d;
    const slot = image(style.slot);
    const size = SLOT * px, step = size + px;
    const columns = Math.floor((right - left + px) / step);
    const rows = Math.floor((bottom - top + px) / step);
    const contents = [...childrenOf(bucket.id).map(b => ({bucket: b})), ...itemsIn(bucket.id).map(i => ({item: i}))];
    const slots = columns * rows;
    if (!slot || slots < 1) {
      const count = totalItems(bucket.id);
      if (count && h >= 2 * CELL) {
        g.font = "12px 'Share Tech Mono', monospace";
        g.textAlign = "right";
        g.textBaseline = "bottom";
        shadowText(g, itemCount(count), x + w - pad, y + h - pad / 2, style.text, style.shadow);
      }
      return;
    }
    const start = left + (right - left + px - columns * step) / 2;  // center the slots in the space
    for (let n = 0; n < slots; n++) {
      const sx = start + (n % columns) * step, sy = top + Math.floor(n / columns) * step;
      g.drawImage(slot, sx, sy, size, size);
      const content = contents[n];
      if (!content) {
        continue;
      }
      if (n === slots - 1 && contents.length > slots) {
        g.font = "bold 16px 'Share Tech Mono', monospace";
        g.textAlign = "center";
        g.textBaseline = "middle";
        shadowText(g, "+" + (contents.length - n), sx + size / 2, sy + size / 2, "#ffffff", "#1a1a1a");
        slotHits.push({x: sx, y: sy, size: size, bucket: bucket, more: true});
        break;
      }
      drawSlotContent(g, content, sx, sy, size, px);
      slotHits.push({x: sx, y: sy, size: size, ...content});
    }
  }

  // A container shows its icon and how many items are in it. An item shows its icon, or the first
  // letter of its title, and its quantity.
  function drawSlotContent(g, content, x, y, size, px) {
    const path = content.bucket ? "containers/" + (content.bucket.icon || DEFAULT_ICON)
      : content.item.icon ? "items/" + content.item.icon : null;
    const icon = path && image(path);
    if (icon) {
      const s = iconSize(px);
      g.drawImage(icon, x + (size - s) / 2, y + (size - s) / 2, s, s);
    } else if (content.item) {
      g.font = `bold ${px > 1 ? 18 : 11}px 'Share Tech Mono', monospace`;
      g.textAlign = "center";
      g.textBaseline = "middle";
      shadowText(g, content.item.title.charAt(0).toUpperCase(), x + size / 2, y + size / 2, "#ffffff", "#1a1a1a");
    }
    const count = content.bucket ? totalItems(content.bucket.id) : content.item.quantity;
    if (count > 1 || (content.bucket && count)) {
      g.font = "bold 12px 'Share Tech Mono', monospace";
      g.textAlign = "right";
      g.textBaseline = "bottom";
      shadowText(g, String(count), x + size - 2 * px, y + size - px / 2, "#ffffff", "#1a1a1a");
    }
    if (content.bucket && content.bucket.id === selectedId) {
      highlight(g, x, y, size, size);
    }
  }

  // Editing draws every bucket where it is on the grid, without slots
  function drawEditBucket(bucket) {
    const r = rectOf(bucket);
    const x = r.x * CELL, y = r.y * CELL, w = r.width * CELL, h = r.height * CELL;
    drawFrame(ctx, bucket, x, y, w, h, artScale(w, h));
    if (bucket.id === selectedId) {
      highlight(ctx, x, y, w, h);
      ctx.fillStyle = "#1565c0";
      ctx.fillRect(x + w - 6, y + h - 6, 12, 12);
    }
  }

  // ---------- Windows: an open container, and an item's details ----------

  const $containerWindow = $("#container-window");
  const containerCanvas = $("#container-canvas")[0];
  const containerCtx = containerCanvas.getContext("2d");
  let openId = null;  // the container that's open
  let windowHits = [];
  const WINDOW_COLUMNS = 6;

  function isContainer(bucket) {
    return !!(bucket && bucket.parent_id);
  }

  // Position a window next to a slot, inside the rooms area
  function placeWindow($window, anchor) {
    const area = $(".rooms-layout")[0].getBoundingClientRect();
    const width = $window.outerWidth();
    let left = anchor.right - area.left + 8;
    if (anchor.right + width + 8 > window.innerWidth) {
      left = Math.max(0, anchor.left - area.left - width - 8);
    }
    $window.css({left: left, top: Math.max(0, anchor.top - area.top)});
  }

  function openContainer(bucket, anchor) {
    closeItem();
    openId = bucket.id;
    $containerWindow.prop("hidden", false);
    $("#container-back").prop("hidden", !isContainer(byId(bucket.parent_id)));
    drawContainerWindow();
    if (anchor) {
      placeWindow($containerWindow, anchor);
    }
  }

  function closeContainer() {
    openId = null;
    $containerWindow.prop("hidden", true);
  }

  // The open container, as big as its contents need
  function drawContainerWindow() {
    const bucket = byId(openId);
    if (!bucket || editing) {
      closeContainer();
      return;
    }
    const px = VIEW_PX, d = EDGE * px, step = SLOT * px + px;
    const count = childrenOf(bucket.id).length + itemsIn(bucket.id).length;
    const rows = Math.min(6, Math.max(2, Math.ceil((count + 1) / WINDOW_COLUMNS)));
    const width = 2 * d + WINDOW_COLUMNS * step + 2 * px;
    const height = Math.max(d, 4 + LABEL) + rows * step + d + px;
    sizeCanvasTo(containerCanvas, width, height);
    windowHits = [];
    drawRoom(containerCtx, bucket, 0, 0, width, height, px, windowHits);
  }

  $("#container-close").on("click", closeContainer);
  $("#container-back").on("click", function() {
    const parent = byId(byId(openId).parent_id);
    select(parent.id);
    openContainer(parent);
  });

  const $itemWindow = $("#item-window");

  function showItem(item, anchor) {
    const bucket = byId(item.bucket_id);
    $("#item-title").text(item.title);
    $("#item-picture").empty().append(item.photo
      ? $("<img>", {src: item.photo, alt: ""})
      : item.icon ? $("<img>", {src: artUrl + "items/" + item.icon, alt: "", class: "pixelated"})
        : $("<span>").text(item.title.charAt(0).toUpperCase()));
    const details = [["Status", item.status], ["Condition", item.condition], ["On hand", item.quantity],
      ["Cost", item.cost && "$" + item.cost], ["Price", item.price && "$" + item.price],
      ["In", bucket && path(bucket)]];
    $("#item-details").empty().append(details.filter(([, value]) => value !== null && value !== undefined && value !== "")
      .flatMap(([name, value]) => [$("<dt>").text(name), $("<dd>").text(value)]));
    $("#item-open").data("url", `${listingUrl}/${item.id}`);
    $itemWindow.prop("hidden", false);
    placeWindow($itemWindow, anchor);
  }

  function closeItem() {
    $itemWindow.prop("hidden", true);
  }

  $("#item-close").on("click", closeItem);
  $("#item-open").on("click", function() {
    window.location.href = $(this).data("url");
  });

  $(document).on("keydown", function(e) {
    if (e.key === "Escape") {
      if (!$itemWindow.prop("hidden")) {
        closeItem();
      } else {
        closeContainer();
      }
    }
  });

  // The filled slot under a point in a canvas's pixels
  function hitAt(list, x, y) {
    return list.find(h => x >= h.x && x < h.x + h.size && y >= h.y && y < h.y + h.size) || null;
  }

  function pixelsAt(e, target) {
    const box = target.getBoundingClientRect();
    return {x: e.clientX - box.left, y: e.clientY - box.top};
  }

  // A slot's place on the page, for a window to open next to
  function slotBox(hit, target) {
    const box = target.getBoundingClientRect();
    return {left: box.left + hit.x, top: box.top + hit.y, right: box.left + hit.x + hit.size};
  }

  // Clicking a slot: an item shows its details, a container opens, and +N shows the room's list
  function clickSlot(hit, target) {
    if (hit.item) {
      showItem(hit.item, slotBox(hit, target));
    } else if (hit.more) {
      select(hit.bucket.id);
    } else {
      select(hit.bucket.id);
      openContainer(hit.bucket, slotBox(hit, target));
    }
  }

  $(containerCanvas).on("mousedown", function(e) {
    const p = pixelsAt(e, containerCanvas);
    const hit = hitAt(windowHits, p.x, p.y);
    if (hit) {
      clickSlot(hit, containerCanvas);
    }
  }).on("mousemove", function(e) {
    const p = pixelsAt(e, containerCanvas);
    const hit = hitAt(windowHits, p.x, p.y);
    containerCanvas.style.cursor = hit ? "pointer" : "default";
    containerCanvas.title = hit ? hitTitle(hit) : "";
  });

  function hitTitle(hit) {
    return hit.item ? hit.item.title : hit.more ? "More in " + hit.bucket.label : hit.bucket.label;
  }

  // Viewing, only rooms take clicks and drops; containers are in their slots
  function roomAt(point) {
    return data.buckets.find(b => !b.parent_id && point.x >= b.x && point.x <= b.x + b.width &&
      point.y >= b.y && point.y <= b.y + b.height) || null;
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
      const p = pixelsAt(e, canvas);
      const hit = hitAt(hits, p.x, p.y);
      if (hit) {
        clickSlot(hit, canvas);
      } else {
        const room = roomAt(point);
        closeItem();
        closeContainer();
        select(room ? room.id : null);
      }
      return;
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
      const p = pixelsAt(e, canvas);
      const hit = hitAt(hits, p.x, p.y);
      canvas.style.cursor = hit || roomAt(point) ? "pointer" : "default";
      canvas.title = hit ? hitTitle(hit) : "";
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
      color: PALETTE[data.buckets.length % PALETTE.length], style: parent ? parent.style : "stone", icon: null,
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
    closeItem();
    closeContainer();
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

  // Where a dragged item lands: a container's slot, or else the room (or open container) under it
  function dropTarget(e, target) {
    const p = pixelsAt(e.originalEvent, target);
    const hit = hitAt(target === canvas ? hits : windowHits, p.x, p.y);
    if (hit && hit.bucket && !hit.more) {
      return hit.bucket;
    }
    return target === canvas ? roomAt(pointAt(e.originalEvent)) : byId(openId);
  }

  $(canvas).add(containerCanvas).on("dragover", function(e) {
    if (!editing && dropTarget(e, this)) {
      e.preventDefault();
    }
  }).on("drop", function(e) {
    e.preventDefault();
    const bucket = dropTarget(e, this);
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
    $("#container-icon-group").prop("hidden", !isContainer(bucket));
    $(".icon-choice").removeClass("selected").attr("aria-pressed", false)
      .filter(`[data-icon="${bucket.icon || DEFAULT_ICON}"]`).addClass("selected").attr("aria-pressed", true);
    $(".style-pick[data-style]").removeClass("selected").attr("aria-pressed", false)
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

  // Only containers, buckets inside other buckets, pick an icon
  $(".icon-choice").on("click", function() {
    byId(selectedId).icon = $(this).data("icon");
    changed();
    render();
    showPanel();
  });

  $(".style-pick[data-style]").on("click", function() {
    byId(selectedId).style = $(this).data("style");
    changed();
    render();
    showPanel();
  });

  $("#bucket-children").on("click", ".js-select-bucket", function(e) {
    e.preventDefault();
    select($(this).data("id"));
    if (!editing) {
      const box = this.getBoundingClientRect();
      openContainer(byId($(this).data("id")), {left: box.left - 8, top: box.top, right: box.left - 8});
    }
  });

  $("#delete-bucket").on("click", deleteBucket);

  setEditing(editing);
  if (byId(selectedId)) {
    const b = byId(selectedId);
    $(".rooms-scroll").scrollLeft(b.x * CELL - 40).scrollTop(b.y * CELL - 40);
  }
});
