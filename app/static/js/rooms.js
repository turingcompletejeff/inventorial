// Rooms: a little house on a grid. Rooms have walls and a floor, and rooms that touch share a wall
// with a doorway in it. Furniture stands in the rooms: some of it holds things (a fridge, a dresser) and
// opens like a chest when clicked, and some is only for looks (a plant). What a piece holds can be
// items or containers (a bag), and containers can hold more containers.
// Viewing, furniture and items can be clicked and items put away. Editing changes the rooms and the
// furniture, and nothing is saved until Save.
$(function() {
  const PALETTE = ["#a5d6a7", "#fff59d", "#f8bbd0", "#90caf9", "#ffcc80", "#ce93d8", "#bcaaa4"];

  // Pixel art for the inventory windows, in static/img/inventory-UI: a panel, and a slot for each
  // thing in it, like a game inventory. The art is drawn at whole pixels without smoothing.
  const STYLES = {
    stone: {panel: "panel-stone.png", slot: "slot-stone.png", text: "#f4f4ee", shadow: "#202020"},
    iron: {panel: "panel-iron.png", slot: "slot-stone.png", text: "#f4f4ee", shadow: "#202020"},
    wood: {panel: "panel-wood.png", slot: "slot-wood.png", text: "#4a2c14", shadow: "#f8ead0"},
  };
  const EDGE = 8;  // art pixels at each side of a panel that keep their shape; the rest stretches
  const SLOT = 20;  // slot art is 20 x 20 art pixels
  const ICON = 32;  // container and item icons are 32 x 32
  const RESTOCK = "sliced_ui/ui_068.png";  // an exclamation mark, by whatever has items below their min
  const SACK = "backpack.png";  // shows the items lying loose in a room
  const TILES = "household_decor/walls_and_floors.png";  // 32 x 32 tiles, 1 pixel apart
  const DECOR = "household_decor/";
  const DECOR_PADDING = 8;  // empty art pixels around each furniture picture
  const BORDER = "#3a2414";  // the outside of the walls

  const $canvas = $("#rooms-canvas");
  const canvas = $canvas[0];
  const ctx = canvas.getContext("2d");
  const CELL = $canvas.data("cell");  // pixels for each grid cell, and for each wall or floor tile
  const DECOR_SCALE = $canvas.data("decor-scale");  // pixels for each pixel of furniture art
  const DEFAULT_ICON = $canvas.data("default-icon");
  const maxColumns = $canvas.data("max-columns");
  const maxRows = $canvas.data("max-rows");
  let columns = $canvas.data("columns");  // the grid size, saved for each user
  let rows = $canvas.data("rows");
  const layoutUrl = $canvas.data("layout-url");
  const listingUrl = $canvas.data("listing-url");
  const artUrl = $canvas.data("art-url");

  let data = JSON.parse($("#rooms-data").text());
  const catalog = JSON.parse($("#decor-data").text());  // the furniture that can be placed
  let selectedId = $canvas.data("selected") || null;
  let editing = $canvas.data("editing") === true;
  let drag = null;  // {type: "draw" | "move" | "resize" | "grid", ...}
  let placing = null;  // the catalog piece picked to place, and where the mouse is: {piece, flipped, x, y}

  const ratio = window.devicePixelRatio || 1;
  const GRIP = 12;  // room in pixels past the grid for the grid's resize grip

  // The inventory windows are drawn at 2 screen pixels per art pixel, rounded to whole device pixels
  const VIEW_PX = Math.max(1, Math.round(2 * ratio)) / ratio;

  // Pictures load the first time they're drawn, and everything is drawn again once one arrives
  const art = {};  // images by path under static/img/inventory-UI: null while loading
  function image(path) {
    if (!(path in art)) {
      art[path] = null;
      const img = new Image();
      img.onload = () => {
        art[path] = img;
        render();
        if (openId) {
          drawContainerWindow();
        }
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
      width = (Math.max(0, ...rooms().map(b => b.x + b.width)) + 1) * CELL;
      height = (Math.max(0, ...rooms().map(b => b.y + b.height)) + 1) * CELL;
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
      columns: Math.max(5, ...rooms().map(b => b.x + b.width)),
      rows: Math.max(5, ...rooms().map(b => b.y + b.height)),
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

  function clamp(value, min, max) {
    return Math.max(min, Math.min(max, value));
  }

  // ---------- Buckets: rooms, furniture and containers ----------

  function byId(id) {
    return data.buckets.find(b => b.id === id);
  }

  function rooms() {
    return data.buckets.filter(b => b.kind === "room");
  }

  function furniture() {
    return data.buckets.filter(b => b.kind === "furniture");
  }

  function childrenOf(id) {
    return data.buckets.filter(b => b.parent_id === id);
  }

  function descendantIds(id) {
    return childrenOf(id).flatMap(child => [child.id, ...descendantIds(child.id)]);
  }

  function path(bucket) {
    const labels = [];
    for (let b = bucket; b && labels.length < 50; b = byId(b.parent_id)) {
      labels.unshift(b.label);
    }
    return labels.join(" > ");
  }

  // Rooms, containers and furniture that holds things can have items. Decorations can't.
  function holdsThings(bucket) {
    return bucket.kind !== "furniture" || bucket.storage;
  }

  function itemsIn(id) {
    return data.items.filter(item => item.bucket_id === id);
  }

  function totalItems(id) {
    return [id, ...descendantIds(id)].reduce((sum, bucketId) => sum + itemsIn(bucketId).length, 0);
  }

  // Items below their min. The server finds them for the page, and setQuantity keeps up with changes made here.
  function needsRestock(item) {
    return data.restock.includes(item.id);
  }

  function hasRestock(id) {
    return [id, ...descendantIds(id)].some(bucketId => itemsIn(bucketId).some(needsRestock));
  }

  function itemCount(count) {
    return count === 1 ? "1 item" : count + " items";
  }

  function pieceFor(sprite) {
    return catalog.find(piece => piece.sprite === sprite);
  }

  // Where a room or piece of furniture is drawn, in cells, counting a move or resize that's under way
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

  function overlaps(a, b) {
    return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  }

  function inside(point, r) {
    return point.x >= r.x && point.x < r.x + r.width && point.y >= r.y && point.y < r.y + r.height;
  }

  // A piece dropped partly over a room's edge is pushed back inside the room its middle is in
  function fitInRoom(rect) {
    const room = roomAt({x: rect.x + rect.width / 2, y: rect.y + rect.height / 2});
    if (!room || rect.width > room.width || rect.height > room.height) {
      return null;
    }
    return {room: room, x: clamp(rect.x, room.x, room.x + room.width - rect.width),
      y: clamp(rect.y, room.y, room.y + room.height - rect.height)};
  }

  function roomAt(point) {
    return rooms().find(room => inside(point, rectOf(room))) || null;
  }

  // The front-most piece of furniture under a point, in cells
  function furnitureAt(point, onlyStorage) {
    const found = drawOrder(furniture()).filter(b => (!onlyStorage || b.storage) && inside(point, rectOf(b)));
    return found.length ? found[found.length - 1] : null;
  }

  // Further back first, so pieces in front are drawn over the ones behind
  function drawOrder(pieces) {
    return pieces.slice().sort((a, b) => (rectOf(a).y + rectOf(a).height) - (rectOf(b).y + rectOf(b).height) || a.id - b.id);
  }

  // Rooms can touch but not overlap. A room dropped over others clicks to the nearest place beside
  // them, or null when there is none.
  function settle(rect, skipId) {
    const others = rooms().filter(room => room.id !== skipId);
    const free = r => r.x >= 0 && r.y >= 0 && r.x + r.width <= columns && r.y + r.height <= rows &&
      !others.some(room => overlaps(room, r));
    if (free(rect)) {
      return rect;
    }
    let best = null;
    others.filter(room => overlaps(room, rect)).forEach(room => {
      [{x: room.x - rect.width}, {x: room.x + room.width}, {y: room.y - rect.height}, {y: room.y + room.height}].forEach(move => {
        const candidate = {...rect, ...move};
        const distance = Math.abs(candidate.x - rect.x) + Math.abs(candidate.y - rect.y);
        if (free(candidate) && (!best || distance < best.distance)) {
          best = {...candidate, distance: distance};
        }
      });
    });
    return best && best.distance <= 2 ? {x: best.x, y: best.y, width: best.width, height: best.height} : null;
  }

  // ---------- Walls, floors and doorways ----------

  // Which rows of a wall's tiles make the wall: a trim along the top, plain wall, then a rail and
  // panels at the bottom. Small rooms get a shorter wall.
  function wallRows(height) {
    return height >= 7 ? [0, 2, 3] : height >= 5 ? [0, 3] : height >= 3 ? [3] : [];
  }

  function wallHeight(room) {
    return wallRows(rectOf(room).height).length;
  }

  function floorTile(room) {
    return {col: room.floor % 12, row: 4 + Math.floor(room.floor / 12)};
  }

  function drawTile(g, tiles, col, row, x, y) {
    g.drawImage(tiles, 1 + 33 * col, 1 + 33 * row, 32, 32, x, y, CELL, CELL);
  }

  // Where rooms touch, a doorway goes in the middle of the wall they share. Rooms side by side get
  // it below their walls, and a room under another gets it through its wall.
  function doorways() {
    const doors = [];
    const all = rooms().map(room => ({room: room, ...rectOf(room)}));
    all.forEach(a => all.forEach(b => {
      if (a.x + a.width === b.x) {
        const top = Math.max(a.y + wallHeight(a.room), b.y + wallHeight(b.room));
        const bottom = Math.min(a.y + a.height, b.y + b.height);
        if (bottom - top >= 1) {
          doors.push({across: false, x: b.x, y: top + Math.floor((bottom - top - 1) / 2), a: a.room, b: b.room});
        }
      } else if (a.y + a.height === b.y) {
        const left = Math.max(a.x, b.x), right = Math.min(a.x + a.width, b.x + b.width);
        if (right - left >= 1) {
          doors.push({across: true, x: left + Math.floor((right - left - 1) / 2), y: b.y, a: a.room, b: b.room});
        }
      }
    }));
    return doors;
  }

  // A room's floor, its wall along the top, and its label on the wall
  function drawRoomInside(g, tiles, room) {
    const r = rectOf(room);
    const floor = floorTile(room);
    const wall = wallRows(r.height);
    for (let i = 0; i < r.width; i++) {
      for (let j = 0; j < r.height; j++) {
        if (j < wall.length) {
          drawTile(g, tiles, room.wall, wall[j], (r.x + i) * CELL, (r.y + j) * CELL);
        } else {
          drawTile(g, tiles, floor.col, floor.row, (r.x + i) * CELL, (r.y + j) * CELL);
        }
      }
    }
  }

  function drawRoomBorder(g, room) {
    const r = rectOf(room);
    g.strokeStyle = BORDER;
    g.lineWidth = 6;
    g.strokeRect(r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL);
  }

  // A doorway clears the border between two rooms, and the wall of the room below, and shows the floor
  function drawDoor(g, tiles, door) {
    const x = door.x * CELL, y = door.y * CELL;
    const a = floorTile(door.a), b = floorTile(door.b);
    g.save();
    g.beginPath();
    if (door.across) {
      const depth = wallHeight(door.b) * CELL;
      g.rect(x, y - 4, CELL, depth + 4);
      g.clip();
      drawTile(g, tiles, a.col, a.row, x, y - CELL);
      for (let j = 0; j <= wallHeight(door.b); j++) {
        drawTile(g, tiles, b.col, b.row, x, y + j * CELL);
      }
      g.restore();
      g.fillStyle = BORDER;
      g.fillRect(x - 3, y - 4, 4, depth + 4);
      g.fillRect(x + CELL - 1, y - 4, 4, depth + 4);
    } else {
      g.rect(x - 4, y, 8, CELL);
      g.clip();
      drawTile(g, tiles, a.col, a.row, x - CELL, y);
      drawTile(g, tiles, b.col, b.row, x, y);
      g.restore();
      g.fillStyle = BORDER;
      g.fillRect(x - 4, y - 3, 8, 4);
      g.fillRect(x - 4, y + CELL - 1, 8, 4);
    }
  }

  // The room's color tag and label, on its wall
  function drawRoomLabel(g, room) {
    const r = rectOf(room);
    const x = r.x * CELL + 8, y = r.y * CELL + 7;
    g.fillStyle = "#202020";
    g.fillRect(x, y + 2, 10, 10);
    g.fillStyle = room.color;
    g.fillRect(x + 1, y + 3, 8, 8);
    g.font = "bold 14px 'Share Tech', sans-serif";
    g.textAlign = "left";
    g.textBaseline = "top";
    const label = room.label.toUpperCase();
    shadowText(g, label, x + 15, y, "#ffffff", "#202020");
    if (!editing && hasRestock(room.id)) {
      drawRestock(g, x + 17 + g.measureText(label).width, y - 4, 22);
    }
  }

  // ---------- Furniture ----------

  // The furniture art is drawn smaller than it is, so it's smoothed. It stands at the bottom middle of its cells.
  function spriteBox(sprite, rect) {
    const img = image(DECOR + sprite);
    if (!img) {
      return null;
    }
    const w = (img.width - 2 * DECOR_PADDING) * DECOR_SCALE, h = (img.height - 2 * DECOR_PADDING) * DECOR_SCALE;
    return {img: img, x: (rect.x + rect.width / 2) * CELL - w / 2, y: (rect.y + rect.height) * CELL - h, w: w, h: h};
  }

  // Flipped, it's mirrored in place: the box around it stays the same
  function drawSprite(g, sprite, rect, flipped, alpha) {
    const box = spriteBox(sprite, rect);
    if (!box) {
      return null;
    }
    g.save();
    g.globalAlpha = alpha || 1;
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = "high";
    if (flipped) {
      g.translate(2 * box.x + box.w, 0);
      g.scale(-1, 1);
    }
    g.drawImage(box.img, DECOR_PADDING, DECOR_PADDING, box.img.width - 2 * DECOR_PADDING, box.img.height - 2 * DECOR_PADDING,
      box.x, box.y, box.w, box.h);
    g.restore();
    return box;
  }

  // A count of what's inside, at the corner of a piece that holds things
  function drawBadge(g, text, x, y) {
    g.font = "bold 12px 'Share Tech Mono', monospace";
    const w = Math.max(16, g.measureText(text).width + 8);
    g.fillStyle = "#202020";
    g.fillRect(x - w, y, w, 16);
    g.fillStyle = "#3b3b3b";
    g.fillRect(x - w + 1, y + 1, w - 2, 14);
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillStyle = "#ffffff";
    g.fillText(text, x - w / 2, y + 8.5);
  }

  // The exclamation mark, with its top left corner at x, y. It's grey, so a light glow sets it off from what's behind it.
  function drawRestock(g, x, y, height) {
    const mark = image(RESTOCK);
    if (mark) {
      g.save();
      g.imageSmoothingEnabled = true;
      g.imageSmoothingQuality = "high";
      g.shadowColor = "#ffffff";
      g.shadowBlur = 5 * ratio;
      for (let glow = 0; glow < 3; glow++) {  // one shadow is faint
        g.drawImage(mark, x, y, height * mark.width / mark.height, height);
      }
      g.restore();
    }
  }

  // ---------- Drawing ----------

  let hits = [];  // what can be clicked on the rooms canvas, front-most last: {x, y, w, h, bucket | items}

  function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    hits = [];

    if (editing) {
      // The grid only shows while editing. Viewing leaves the background clear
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

    const tiles = image(TILES);
    if (tiles) {
      rooms().forEach(room => drawRoomInside(ctx, tiles, room));
      rooms().forEach(room => drawRoomBorder(ctx, room));
      doorways().forEach(door => drawDoor(ctx, tiles, door));
    }
    rooms().forEach(room => drawRoomLabel(ctx, room));

    drawOrder(furniture()).forEach(piece => {
      const r = rectOf(piece);
      const box = drawSprite(ctx, piece.sprite, r, piece.flipped);
      if (box && piece.storage) {
        hits.push({x: box.x, y: box.y, w: box.w, h: box.h, bucket: piece});
        const count = totalItems(piece.id);
        if (count && !editing) {
          drawBadge(ctx, String(count), box.x + box.w + 4, box.y - 4);
        }
        if (!editing && hasRestock(piece.id)) {
          // Floating above the piece, but not past the top of its room
          drawRestock(ctx, box.x + box.w / 2 - 9, Math.max(box.y - 30, rectOf(byId(piece.parent_id)).y * CELL + 6), 26);
        }
      }
    });

    // Items lying loose in a room are in a sack in its corner, which opens like a chest
    if (!editing) {
      rooms().forEach(room => {
        const count = itemsIn(room.id).length;
        const sack = image("containers/" + SACK);
        if (count && sack) {
          const r = rectOf(room), s = iconSize(1);
          const x = (r.x + r.width) * CELL - s - 6, y = (r.y + r.height) * CELL - s - 6;
          ctx.drawImage(sack, x, y, s, s);
          drawBadge(ctx, String(count), x + s + 2, y - 6);
          if (itemsIn(room.id).some(needsRestock)) {
            drawRestock(ctx, x + s / 2 - 9, y - 30, 26);
          }
          hits.push({x: x, y: y, w: s, h: s, bucket: room, items: true});
        }
      });
    }

    // What's picked: a highlight, and for a room while editing, its resize handle
    const selected = byId(selectedId);
    if (selected && (selected.kind === "room" || selected.kind === "furniture")) {
      const r = rectOf(selected);
      const box = selected.kind === "furniture" ? spriteBox(selected.sprite, r) : null;
      if (box) {
        highlight(ctx, box.x, box.y, box.w, box.h);
      } else {
        highlight(ctx, r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL);
      }
      if (editing && selected.kind === "room") {
        ctx.fillStyle = "#1565c0";
        ctx.fillRect((r.x + r.width) * CELL - 6, (r.y + r.height) * CELL - 6, 12, 12);
      }
    }

    if (drag && drag.type === "draw") {
      const r = drawRect(drag);
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = settle(r) === r ? "#222" : "#c62828";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x * CELL, r.y * CELL, r.width * CELL, r.height * CELL);
      ctx.setLineDash([]);
    }

    // A piece being placed follows the mouse, red where it can't go
    if (placing && placing.x !== undefined) {
      const place = fitInRoom(placeRect(placing));
      const r = place ? {...placeRect(placing), x: place.x, y: place.y} : placeRect(placing);
      drawSprite(ctx, placing.piece.sprite, r, placing.flipped, 0.65);
      ctx.strokeStyle = place ? "#1565c0" : "#c62828";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x * CELL + 1, r.y * CELL + 1, r.width * CELL - 2, r.height * CELL - 2);
    }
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

  // ---------- Windows: what a piece of furniture or a container holds, and an item's details ----------

  const $containerWindow = $("#container-window");
  const containerCanvas = $("#container-canvas")[0];
  const containerCtx = containerCanvas.getContext("2d");
  let openId = null;  // what's open
  let windowHits = [];
  const WINDOW_COLUMNS = 6;

  // What a window shows: the containers inside, then the items. A room's window is its loose items.
  function contentsOf(bucket) {
    const containers = bucket.kind === "room" ? [] : childrenOf(bucket.id).filter(b => b.kind === "container");
    return [...containers.map(b => ({bucket: b})), ...itemsIn(bucket.id).map(i => ({item: i}))];
  }

  // Position a window next to what opened it, inside the rooms area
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
    const parent = byId(bucket.parent_id);
    $containerWindow.prop("hidden", false);
    $("#container-back").prop("hidden", !parent || parent.kind === "room");
    drawContainerWindow();
    if (anchor) {
      placeWindow($containerWindow, anchor);
    }
  }

  function closeContainer() {
    openId = null;
    $containerWindow.prop("hidden", true);
  }

  // The open window, as big as what's in it needs: a panel with a slot for each thing.
  // What doesn't fit is counted on the last slot.
  function drawContainerWindow() {
    const bucket = byId(openId);
    if (!bucket || editing) {
      closeContainer();
      return;
    }
    const g = containerCtx, px = VIEW_PX, d = EDGE * px, size = SLOT * px, step = size + px;
    const contents = contentsOf(bucket);
    const rows = Math.min(6, Math.max(2, Math.ceil((contents.length + 1) / WINDOW_COLUMNS)));
    const width = 2 * d + WINDOW_COLUMNS * step + 2 * px;
    const height = Math.max(d, 4 + LABEL) + rows * step + d + px;
    sizeCanvasTo(containerCanvas, width, height);
    windowHits = [];

    const style = STYLES[bucket.style] || STYLES.stone;
    const panel = image(style.panel), slot = image(style.slot);
    if (!panel || !slot) {
      return;
    }
    drawPanel(g, panel, 0, 0, width, height, px);
    const pad = d / 2, tag = 8;
    g.fillStyle = style.shadow;
    g.fillRect(pad, pad + 2, tag + 2, tag + 2);
    g.fillStyle = bucket.color;
    g.fillRect(pad + 1, pad + 3, tag, tag);
    g.font = "bold 14px 'Share Tech', sans-serif";
    g.textAlign = "left";
    g.textBaseline = "top";
    shadowText(g, bucket.label.toUpperCase(), pad + tag + 6, pad, style.text, style.shadow);

    const top = Math.max(d, pad + LABEL), left = d + px;
    const slots = WINDOW_COLUMNS * rows;
    for (let n = 0; n < slots; n++) {
      const sx = left + (n % WINDOW_COLUMNS) * step, sy = top + Math.floor(n / WINDOW_COLUMNS) * step;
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
        windowHits.push({x: sx, y: sy, w: size, h: size, bucket: bucket, more: true});
        break;
      }
      drawSlotContent(g, content, sx, sy, size, px);
      windowHits.push({x: sx, y: sy, w: size, h: size, ...content});
    }
  }

  // A container shows its icon and how many items are in it. An item shows its icon, or the first
  // letter of its title, and its quantity.
  function drawSlotContent(g, content, x, y, size, px) {
    const iconPath = content.bucket ? "containers/" + (content.bucket.icon || DEFAULT_ICON)
      : content.item.icon ? "items/" + content.item.icon : null;
    const icon = iconPath && image(iconPath);
    if (icon) {
      const s = iconSize(px);
      g.drawImage(icon, x + (size - s) / 2, y + (size - s) / 2, s, s);
    } else if (content.item) {
      g.font = "bold 18px 'Share Tech Mono', monospace";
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
    if (content.bucket ? hasRestock(content.bucket.id) : needsRestock(content.item)) {
      drawRestock(g, x, y, 18);
    }
    if (content.bucket && content.bucket.id === selectedId) {
      highlight(g, x, y, size, size);
    }
  }

  $("#container-close").on("click", closeContainer);
  $("#container-back").on("click", function() {
    const parent = byId(byId(openId).parent_id);
    select(parent.id);
    openContainer(parent);
  });

  const $itemWindow = $("#item-window");

  function showItem(item, anchor) {
    $("#item-title").text(item.title);
    $("#item-picture").empty().append(item.photo
      ? $("<img>", {src: item.photo, alt: ""})
      : item.icon ? $("<img>", {src: artUrl + "items/" + item.icon, alt: "", class: "pixelated"})
        : $("<span>").text(item.title.charAt(0).toUpperCase()));
    showItemDetails(item);
    $("#item-open").data("url", `${listingUrl}/${item.id}`);
    $itemWindow.data("item", item.id).prop("hidden", false);
    placeWindow($itemWindow, anchor);
  }

  function showItemDetails(item) {
    const bucket = byId(item.bucket_id);
    const details = [["Status", item.status], ["Condition", item.condition], ["On hand", item.quantity],
      ["Cost", item.cost && "$" + item.cost], ["Price", item.price && "$" + item.price],
      ["In", bucket && path(bucket)]];
    $("#item-details").empty().append(details.filter(([, value]) => value !== null && value !== undefined && value !== "")
      .flatMap(([name, value]) => [$("<dt>").text(name), $("<dd>").text(value)]));
  }

  function closeItem() {
    $itemWindow.prop("hidden", true);
  }

  $("#item-close").on("click", closeItem);
  $("#item-open").on("click", function() {
    window.location.href = $(this).data("url");
  });

  $(document).on("keydown", function(e) {
    if (e.key !== "Escape" || trashDialog.open) {  // Escape closes the dialog by itself
      return;
    }
    if (placing) {
      stopPlacing();
    } else if (!$itemWindow.prop("hidden")) {
      closeItem();
    } else {
      closeContainer();
    }
  });

  // What can be clicked under a point in a canvas's pixels, front-most first
  function hitAt(list, x, y) {
    return list.slice().reverse().find(h => x >= h.x && x < h.x + h.w && y >= h.y && y < h.y + h.h) || null;
  }

  function pixelsAt(e, target) {
    const box = target.getBoundingClientRect();
    return {x: e.clientX - box.left, y: e.clientY - box.top};
  }

  // A hit's place on the page, for a window to open next to
  function hitBox(hit, target) {
    const box = target.getBoundingClientRect();
    return {left: box.left + hit.x, top: box.top + hit.y, right: box.left + hit.x + hit.w};
  }

  // Clicking: an item shows its details, furniture or a container opens, and +N shows the list on the side
  function clickHit(hit, target) {
    if (hit.item) {
      showItem(hit.item, hitBox(hit, target));
    } else if (hit.more) {
      select(hit.bucket.id);
    } else {
      select(hit.bucket.id);
      openContainer(hit.bucket, hitBox(hit, target));
    }
  }

  $(containerCanvas).on("mousedown", function(e) {
    const p = pixelsAt(e, containerCanvas);
    const hit = hitAt(windowHits, p.x, p.y);
    if (hit) {
      clickHit(hit, containerCanvas);
    }
  }).on("mousemove", function(e) {
    const p = pixelsAt(e, containerCanvas);
    const hit = hitAt(windowHits, p.x, p.y);
    containerCanvas.style.cursor = hit ? "pointer" : "default";
    containerCanvas.title = hit ? hitTitle(hit) : "";
  });

  function hitTitle(hit) {
    return hit.item ? hit.item.title : hit.more ? "More in " + hit.bucket.label
      : hit.items ? "Items in " + hit.bucket.label : hit.bucket.label;
  }

  // ---------- Mouse ----------

  function pointAt(e) {
    const box = canvas.getBoundingClientRect();
    return {x: (e.clientX - box.left) / CELL, y: (e.clientY - box.top) / CELL};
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

  // A position in cells: to the nearest screen pixel, or with snapping on, to the nearest dot
  function snap(value, free) {
    return free ? Math.round(value * CELL) / CELL : Math.round(value);
  }

  // Where a piece being placed would go, centered on the mouse: anywhere, or on the dots with Shift held
  function placeRect(place) {
    const w = place.piece.width, h = place.piece.height;
    return {x: snap(place.x - w / 2, !place.snap), y: snap(place.y - h / 2, !place.snap), width: w, height: h};
  }

  function onHandle(point) {
    const b = byId(selectedId);
    return b && b.kind === "room" && Math.abs(point.x - (b.x + b.width)) < 0.4 && Math.abs(point.y - (b.y + b.height)) < 0.4;
  }

  function onGridGrip(point) {
    return point.x > columns - 0.4 && point.y > rows - 0.4;
  }

  $canvas.on("mousedown", function(e) {
    if (e.button !== 0) {
      return;
    }
    e.preventDefault();
    $canvas.addClass("mouse-focus");  // no focus outline, see rooms.css
    canvas.focus({preventScroll: true});
    const point = pointAt(e);

    if (!editing) {
      const p = pixelsAt(e, canvas);
      const hit = hitAt(hits, p.x, p.y);
      if (hit) {
        clickHit(hit, canvas);
      } else {
        const room = roomAt(point);
        closeItem();
        closeContainer();
        select(room ? room.id : null);
      }
      return;
    }

    if (placing) {
      placeFurniture(placeRect({...placing, ...point, snap: e.shiftKey}), e.ctrlKey || e.metaKey);
      return;
    }
    const piece = furnitureAt(point, false);
    const room = roomAt(point);
    if (onHandle(point)) {
      const b = byId(selectedId);
      drag = {type: "resize", bucket: b, width: b.width, height: b.height};
    } else if (onGridGrip(point)) {
      drag = {type: "grid"};
    } else if (piece) {
      select(piece.id);
      drag = {type: "move", bucket: piece, start: point, dx: 0, dy: 0, ids: [piece.id]};
    } else if (room) {
      select(room.id);
      const ids = [room.id, ...childrenOf(room.id).filter(b => b.kind === "furniture").map(b => b.id)];
      drag = {type: "move", bucket: room, start: point, dx: 0, dy: 0, ids: ids};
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
    } else if (placing) {
      placing.x = point.x;
      placing.y = point.y;
      placing.snap = e.shiftKey;
      canvas.style.cursor = "copy";
      render();
    } else if (onHandle(point) || onGridGrip(point)) {
      canvas.style.cursor = "nwse-resize";
    } else if (furnitureAt(point, false) || roomAt(point)) {
      canvas.style.cursor = "move";
      const piece = furnitureAt(point, false);
      canvas.title = piece ? piece.label : "";
    } else {
      canvas.style.cursor = "crosshair";
      canvas.title = "";
    }
  }).on("mouseleave", function() {
    if (placing) {
      delete placing.x;
      render();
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
      // Rooms move by whole cells. Furniture moves freely, or onto the dots with Shift held.
      const b = drag.bucket, free = b.kind === "furniture" && !e.shiftKey;
      const x = snap(b.x + point.x - drag.start.x, free), y = snap(b.y + point.y - drag.start.y, free);
      drag.dx = clamp(x, 0, columns - b.width) - b.x;
      drag.dy = clamp(y, 0, rows - b.height) - b.y;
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
        const room = settle(rect);
        if (room) {
          addRoom(room);
        } else {
          addFlashMessage("warning", "Rooms can touch, but can't overlap. Draw it beside the others.");
        }
      } else {
        select(null);
      }
    } else if (finished.type === "move" && (finished.dx || finished.dy)) {
      moveBy(finished);
    } else if (finished.type === "resize" && (finished.width !== finished.bucket.width || finished.height !== finished.bucket.height)) {
      resizeRoom(finished);
    }
    render();
  });

  // A room moves with its furniture, and clicks into place beside the rooms it touches. Furniture
  // moves to whichever room it's dropped in.
  function moveBy(move) {
    const b = move.bucket;
    const target = {x: b.x + move.dx, y: b.y + move.dy, width: b.width, height: b.height};
    if (b.kind === "room") {
      const place = settle(target, b.id);
      if (!place) {
        addFlashMessage("warning", "Rooms can touch, but can't overlap.");
        return;
      }
      move.ids.forEach(id => {
        byId(id).x += place.x - b.x;
        byId(id).y += place.y - b.y;
      });
    } else {
      const place = fitInRoom(target);
      if (!place) {
        addFlashMessage("warning", "Furniture has to stand inside a room.");
        return;
      }
      b.x = place.x;
      b.y = place.y;
      b.parent_id = place.room.id;
    }
    changed();
  }

  // Furniture stays inside its room when the room gets smaller
  function resizeRoom(resize) {
    const room = resize.bucket;
    const rect = {x: room.x, y: room.y, width: resize.width, height: resize.height};
    const pieces = childrenOf(room.id).filter(b => b.kind === "furniture");
    if (rooms().some(other => other.id !== room.id && overlaps(other, rect))) {
      addFlashMessage("warning", "Rooms can touch, but can't overlap.");
      return;
    }
    if (pieces.some(p => p.width > rect.width || p.height > rect.height)) {
      addFlashMessage("warning", "Some of the furniture wouldn't fit. Move it out first.");
      return;
    }
    room.width = rect.width;
    room.height = rect.height;
    pieces.forEach(p => {
      p.x = clamp(p.x, rect.x, rect.x + rect.width - p.width);
      p.y = clamp(p.y, rect.y, rect.y + rect.height - p.height);
    });
    changed();
  }

  $canvas.on("blur", function() {
    // Switching to another browser tab or app also blurs, but the canvas gets the focus back afterwards
    if (document.activeElement !== canvas) {
      $canvas.removeClass("mouse-focus");
    }
  });

  $canvas.on("keydown", function(e) {
    if ((e.key === "Delete" || e.key === "Backspace") && selectedId && editing) {
      e.preventDefault();
      deleteBucket();
    } else if (e.key.toLowerCase() === "f" && editing && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey) {
      flip();
    } else if (e.key === "Escape" && !placing) {
      select(null);
    }
  });

  // ---------- Placing furniture ----------

  function stopPlacing() {
    placing = null;
    $(".decor-pick").removeClass("selected").attr("aria-pressed", false);
    render();
  }

  $(".decor-pick").on("click", function() {
    const sprite = $(this).data("sprite");
    if (placing && placing.piece.sprite === sprite) {
      stopPlacing();
      return;
    }
    placing = {piece: pieceFor(sprite), flipped: false};
    $(".decor-pick").removeClass("selected").attr("aria-pressed", false);
    $(this).addClass("selected").attr("aria-pressed", true);
    canvas.focus({preventScroll: true});
  });

  // Mirror the piece being placed, or else the selected one, so it faces the other way
  function flip() {
    const bucket = byId(selectedId);
    if (placing) {
      placing.flipped = !placing.flipped;
      render();
    } else if (bucket && bucket.kind === "furniture") {
      edit(b => b.flipped = !b.flipped);
    }
  }

  // A piece goes in the room it's clicked in. Ctrl-click places another of the same piece.
  function placeFurniture(rect, another) {
    const place = fitInRoom(rect);
    if (!place) {
      addFlashMessage("warning", "Click inside a room to put the furniture there.");
      return;
    }
    const room = place.room;
    rect = {...rect, x: place.x, y: place.y};
    const piece = placing.piece;
    const label = piece.label.charAt(0).toUpperCase() + piece.label.slice(1);
    const bucket = {
      id: nextNewId--, label: label, kind: "furniture", color: room.color, style: room.style, icon: null,
      sprite: piece.sprite, storage: piece.storage, flipped: placing.flipped, wall: 0, floor: 1, ...rect, parent_id: room.id,
    };
    data.buckets.push(bucket);
    if (!another) {
      stopPlacing();
    }
    changed();
    select(bucket.id);
  }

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

  function addRoom(rect) {
    const bucket = {
      id: nextNewId--, label: "New room", kind: "room", color: PALETTE[rooms().length % PALETTE.length],
      style: "stone", icon: null, sprite: null, storage: false, flipped: false, wall: 0, floor: 1, ...rect, parent_id: null,
    };
    data.buckets.push(bucket);
    changed();
    select(bucket.id);
    $("#bucket-label").trigger("focus").trigger("select");
  }

  // A container has no place on the grid: it's inside furniture or another container
  function addContainer(parent) {
    const bucket = {
      id: nextNewId--, label: "New container", kind: "container", color: parent.color, style: parent.style,
      icon: DEFAULT_ICON, sprite: null, storage: false, flipped: false, wall: 0, floor: 1, x: 0, y: 0, width: 1, height: 1,
      parent_id: parent.id,
    };
    data.buckets.push(bucket);
    changed();
    select(bucket.id);
    $("#bucket-label").trigger("focus").trigger("select");
  }

  // Everything inside goes too. Items in it move up to what it was in when this is saved.
  function deleteBucket() {
    const bucket = byId(selectedId);
    const gone = [bucket.id, ...descendantIds(bucket.id)];
    data.buckets = data.buckets.filter(b => !gone.includes(b.id));
    changed();
    select(bucket.parent_id);
  }

  let fitGrid = !$canvas.data("grid-saved");

  function setEditing(on) {
    editing = on;
    placing = null;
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
        // New buckets have their real ids now. They're saved in the order they're sent, so the
        // selected one is at the same place in the list.
        const index = data.buckets.findIndex(b => b.id === selectedId);
        data = {buckets: response.buckets, items: response.items, restock: response.restock};
        columns = response.columns;
        rows = response.rows;
        selectedId = index >= 0 && data.buckets[index] ? data.buckets[index].id : null;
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
        data = {buckets: response.buckets, items: response.items, restock: response.restock};
        render();
        drawContainerWindow();
        showPanel();
      })
      .fail(xhr => addFlashMessage("danger", errorMessage(xhr)));
  }

  // Items in the side panel can be dragged onto furniture that holds things, a room, or an open window
  $(".rooms-panel").on("dragstart", "li[data-item]", function(e) {
    e.originalEvent.dataTransfer.setData("text/plain", $(this).attr("data-item"));
    e.originalEvent.dataTransfer.effectAllowed = "move";
  });

  // Where a dragged item lands: a container's slot, furniture that holds things, or else the room
  // (or open window) under it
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

  function itemById(id) {
    return data.items.find(item => item.id === id);
  }

  // The number changes right away. The server's number is used once every click has been answered.
  const waiting = {};  // clicks not answered yet, by item id

  function changeQuantity(item, change) {
    const id = item.id;
    setQuantity(id, item.quantity + change);
    waiting[id] = (waiting[id] || 0) + 1;
    $.post(`${listingUrl}/${id}/quantity`, {change: change})
      .always(() => waiting[id]--)
      .done(response => {
        if (!waiting[id]) {
          setQuantity(id, response.quantity);
        }
      })
      .fail(xhr => {
        const known = xhr.responseJSON && xhr.responseJSON.quantity;
        const now = itemById(id);
        if (now) {
          setQuantity(id, known !== undefined && !waiting[id] ? known : now.quantity - change);
        }
        addFlashMessage("danger", errorMessage(xhr));
      });
  }

  function setQuantity(id, quantity) {
    const item = itemById(id);
    if (!item) {
      return;
    }
    item.quantity = quantity;
    data.restock = data.restock.filter(other => other !== id);
    if (item.min !== null && quantity < item.min) {
      data.restock.push(id);
    }
    showRestockNote();
    showQuantity($(`.rooms-panel li[data-item="${id}"]`), item);
    if (!$itemWindow.prop("hidden") && $itemWindow.data("item") === id) {
      showItemDetails(item);
    }
    render();
    drawContainerWindow();
  }

  // The trash button asks whether to delete the item, or only take it out of what it's in
  const trashDialog = $("#trash-dialog")[0];
  let trashId = null;

  function askTrash(item) {
    const bucket = byId(item.bucket_id);
    trashId = item.id;
    $("#trash-title").text(bucket ? `Remove or delete ${item.title}?` : `Delete ${item.title}?`);
    $("#trash-text").text((bucket ? `It's in ${path(bucket)}. You can take it out and keep the item, or delete it completely. ` : "") +
      "Deleting also deletes its photos and comparables, and can't be undone.");
    $("#trash-remove").prop("hidden", !bucket).text(bucket && bucket.kind === "room" ? "Remove from room" : "Remove from container");
    trashDialog.showModal();
    $("#trash-cancel").trigger("focus");  // so a stray Enter doesn't delete anything
  }

  function deleteItem(id) {
    $.post(`${listingUrl}/${id}/delete`)
      .done(() => {
        data.items = data.items.filter(item => item.id !== id);
        data.restock = data.restock.filter(other => other !== id);
        if ($itemWindow.data("item") === id) {
          closeItem();
        }
        render();
        drawContainerWindow();
        showPanel();
      })
      .fail(xhr => addFlashMessage("danger", errorMessage(xhr)));
  }

  $("#trash-remove").on("click", function() {
    trashDialog.close();
    moveItem(trashId, null);
  });

  $("#trash-delete").on("click", function() {
    trashDialog.close();
    deleteItem(trashId);
  });

  $("#trash-cancel").on("click", () => trashDialog.close());

  $(".rooms-panel").on("click", ".item-button", function() {
    const item = itemById(Number($(this).closest("li").attr("data-item")));
    const action = $(this).data("action");
    if (action === "trash") {
      askTrash(item);
    } else {
      changeQuantity(item, action === "plus" ? 1 : -1);
    }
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

  // The art for the buttons on an item, in static/img/inventory-UI
  const ITEM_BUTTONS = {plus: "sliced_ui/ui_201.png", minus: "sliced_ui/ui_202.png", trash: "sliced_ui/ui_203.png"};

  function itemButton(action, label) {
    return $("<button>", {type: "button", class: "item-button", title: label, "aria-label": label, "data-action": action})
      .append($("<img>", {src: artUrl + ITEM_BUTTONS[action], alt: ""}).attr("draggable", false));
  }

  // "4 / 12", or "4" when the item has no max, or nothing for a single item with no min or max. The max is the level to order up to, so there can be
  // more than that on hand. The minus button stops at 0.
  function showQuantity($li, item) {
    const hasMax = item.max !== null;
    const single = item.quantity === 1 && item.min === null && !hasMax;
    $li.find(".item-quantity").text(single ? "" : hasMax ? `${item.quantity} / ${item.max}` : item.quantity)
      .attr("title", `${item.quantity} on hand` + (hasMax ? `, max ${item.max}` : ""));
    $li.find("[data-action=minus]").prop("disabled", item.quantity <= 0);
    $li.find(".restock-mark").prop("hidden", !needsRestock(item));
  }

  function restockMark() {
    return $("<img>", {src: artUrl + RESTOCK, alt: "needs restocking", title: "Below its min", class: "restock-mark"})
      .attr("draggable", false);
  }

  // With something selected, the line is only about what's in it
  function showRestockNote() {
    const bucket = byId(selectedId);
    $("#restock-note").prop("hidden", bucket ? !hasRestock(bucket.id) : !data.restock.length);
  }

  function itemRow(item) {
    // .attr(), because $("<li>", {draggable: ...}) would call jQuery UI's .draggable() instead
    const $li = $("<li>", {"data-item": item.id}).attr("draggable", !editing);
    $("<a>", {href: `${listingUrl}/${item.id}`}).text(item.title).appendTo($li);
    restockMark().appendTo($li);
    $("<small>", {class: "item-quantity"}).appendTo($li);
    $li.append(itemButton("plus", `Add one ${item.title}`), itemButton("minus", `Take away one ${item.title}`),
      itemButton("trash", `Remove or delete ${item.title}`));
    showQuantity($li, item);
    return $li;
  }

  function pressed($buttons, matches) {
    $buttons.removeClass("selected").attr("aria-pressed", false).filter(matches).addClass("selected").attr("aria-pressed", true);
  }

  function showPanel() {
    const bucket = byId(selectedId);
    const loose = itemsIn(null);
    // Viewing with nothing selected, the panel only lists the items that aren't in a room yet, and says
    // when there are items to restock
    showRestockNote();
    $(".rooms-panel").prop("hidden", !bucket && !editing && !loose.length && !data.restock.length);
    $("#rooms-overview").prop("hidden", !!bucket || editing || !loose.length);
    $("#bucket-editor").prop("hidden", !bucket);
    $("#edit-hint").prop("hidden", !!bucket || !editing);

    if (!bucket) {
      $("#unassigned-items").empty().append(loose.map(itemRow));
      return;
    }

    const holds = holdsThings(bucket);
    $("#bucket-path").text(path(bucket));
    if (!$("#bucket-label").is(":focus")) {
      $("#bucket-label").val(bucket.label);
    }
    $("#bucket-color").val(bucket.color);
    pressed($(".swatch"), `[data-color="${bucket.color}"]`);

    $("#room-fields").prop("hidden", bucket.kind !== "room");
    pressed($(".tile-pick[data-wall]"), `[data-wall="${bucket.wall}"]`);
    pressed($(".tile-pick[data-floor]"), `[data-floor="${bucket.floor}"]`);

    const inside = childrenOf(bucket.id).filter(b => b.kind === "container");
    $("#furniture-fields").prop("hidden", bucket.kind !== "furniture");
    $("#flip-furniture").attr("aria-pressed", !!bucket.flipped);
    $("#bucket-storage").prop("checked", !!bucket.storage).prop("disabled", inside.length > 0)
      .attr("title", inside.length ? "Take out the containers inside first" : "");
    $("#style-group").prop("hidden", !holds);
    pressed($(".style-pick[data-style]"), `[data-style="${bucket.style}"]`);

    $("#container-icon-group").prop("hidden", bucket.kind !== "container");
    pressed($(".icon-choice"), `[data-icon="${bucket.icon || DEFAULT_ICON}"]`);

    $("#container-parent-group").prop("hidden", bucket.kind !== "container");
    if (bucket.kind === "container") {
      const own = [bucket.id, ...descendantIds(bucket.id)];
      const places = data.buckets.filter(b => (b.kind === "container" || (b.kind === "furniture" && b.storage)) && !own.includes(b.id));
      $("#container-parent").empty().append(places.map(b => $("<option>", {value: b.id}).text(path(b))
        .prop("selected", b.id === bucket.parent_id)));
    }

    // Inside a room is its furniture. Inside furniture and containers are containers, which are only
    // listed when there are some, or to add one while editing.
    const children = bucket.kind === "room" ? childrenOf(bucket.id).filter(b => editing || holdsThings(b)) : inside;
    $("#inside-group").prop("hidden", !holds || (!editing && bucket.kind !== "room" && !children.length));
    $("#add-container").prop("hidden", bucket.kind === "room");
    $("#bucket-children").empty().append(children.length
      ? children.map(child => $("<li>").append(
          $("<a>", {href: "#", class: "js-select-bucket"}).text(child.label).data("id", child.id),
          !editing && hasRestock(child.id) ? restockMark().attr("title", "Has items below their min") : null,
          $("<small>").text(editing ? "" : " " + itemCount(totalItems(child.id)))))
      : $("<li class='empty-state'>").text(bucket.kind === "room" ? "No furniture yet." : "Nothing inside it."));

    $("#items-group").prop("hidden", !holds);
    if (editing || !holds) {
      return;
    }
    const items = itemsIn(bucket.id);
    $("#bucket-items").empty().append(items.length
      ? items.map(itemRow)
      : $("<li class='empty-state'>").text("No items here yet. Drag one here or add it below."));

    const $select = $("#add-item-select").empty().append($("<option>", {value: ""}).text("add or move an item..."));
    data.items.filter(item => item.bucket_id !== bucket.id).forEach(item => {
      const from = item.bucket_id ? ` (in ${byId(item.bucket_id).label})` : "";
      $("<option>", {value: item.id}).text(item.title + from).appendTo($select);
    });
  }

  function edit(change) {
    change(byId(selectedId));
    changed();
    render();
    showPanel();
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

  $("#bucket-color").on("input change", function() {
    const color = $(this).val();
    edit(b => b.color = color);
  });

  $(".swatch").on("click", function() {
    const color = $(this).data("color");
    edit(b => b.color = color);
  });

  $(".tile-pick[data-wall]").on("click", function() {
    const wall = $(this).data("wall");
    edit(b => b.wall = wall);
  });

  $(".tile-pick[data-floor]").on("click", function() {
    const floor = $(this).data("floor");
    edit(b => b.floor = floor);
  });

  $("#flip-furniture").on("click", function() {
    edit(b => b.flipped = !b.flipped);
  });

  $("#bucket-storage").on("change", function() {
    const storage = this.checked;
    edit(b => b.storage = storage);
  });

  // Only containers pick an icon
  $(".icon-choice").on("click", function() {
    const icon = $(this).data("icon");
    edit(b => b.icon = icon);
  });

  $(".style-pick[data-style]").on("click", function() {
    const style = $(this).data("style");
    edit(b => b.style = style);
  });

  $("#container-parent").on("change", function() {
    const parentId = Number($(this).val());
    edit(b => b.parent_id = parentId);
  });

  $("#add-container").on("click", function() {
    addContainer(byId(selectedId));
  });

  $("#bucket-children").on("click", ".js-select-bucket", function(e) {
    e.preventDefault();
    const child = byId($(this).data("id"));
    select(child.id);
    if (!editing && holdsThings(child)) {
      const box = this.getBoundingClientRect();
      openContainer(child, {left: box.left - 8, top: box.top, right: box.left - 8});
    }
  });

  $("#delete-bucket").on("click", deleteBucket);

  setEditing(editing);
  if (byId(selectedId) && byId(selectedId).kind !== "container") {
    const b = byId(selectedId);
    $(".rooms-scroll").scrollLeft(b.x * CELL - 40).scrollTop(b.y * CELL - 40);
  }
});
