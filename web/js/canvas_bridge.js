/**
 * HTML5 Canvas2D 渲染与静态图片贴图预加载桥接。
 * 接收来自 web_arcade.py 的逻辑坐标系命令，处理 DPR 缩放、Camera2D 水平缩放与裁剪。
 */

export class WebCanvasBridge {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { alpha: false });
    this.logicalWidth = 1280;
    this.logicalHeight = 800;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.images = new Map();
    this._cameraActive = false;
  }

  setLogicalSize(width, height) {
    this.logicalWidth = Math.max(1, Math.round(width));
    this.logicalHeight = Math.max(1, Math.round(height));
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    const targetW = Math.max(1, Math.round(this.logicalWidth * this.dpr));
    const targetH = Math.max(1, Math.round(this.logicalHeight * this.dpr));
    if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
      this.canvas.width = targetW;
      this.canvas.height = targetH;
    }
  }

  async preloadImages(paths) {
    await Promise.all(
      paths.map(
        (relPath) =>
          new Promise((resolve) => {
            const img = new Image();
            img.onload = () => {
              const entry = {
                image: img,
                width: img.naturalWidth || img.width,
                height: img.naturalHeight || img.height,
              };
              const norm = String(relPath).replace(/\\/g, "/");
              const filename = norm.split("/").pop();
              this.images.set(norm, entry);
              this.images.set(`/app/${norm}`, entry);
              this.images.set(filename, entry);
              resolve();
            };
            img.onerror = () => resolve();
            img.src = `./${relPath}`;
          })
      )
    );
  }

  getImage(path) {
    const norm = String(path || "").replace(/\\/g, "/");
    return this.images.get(norm) || this.images.get(norm.split("/").pop()) || null;
  }

  _rgba(r, g, b, a) {
    if (a >= 255) return `rgb(${r | 0},${g | 0},${b | 0})`;
    return `rgba(${r | 0},${g | 0},${b | 0},${(Math.max(0, a) / 255).toFixed(3)})`;
  }

  clear(r, g, b, a, width, height) {
    if (this._cameraActive) {
      this.ctx.restore();
      this._cameraActive = false;
    }
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this.ctx.fillStyle = this._rgba(r, g, b, a);
    this.ctx.fillRect(0, 0, width, height);
  }

  useCamera(vx, vy, vw, vh, pLeft, pRight, pBottom, pTop, hasScissor, sx, sy, sw, sh, winW, winH) {
    if (this._cameraActive) {
      this.ctx.restore();
      this._cameraActive = false;
    }
    this.ctx.save();
    this._cameraActive = true;
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    if (hasScissor) {
      this.ctx.beginPath();
      this.ctx.rect(sx, winH - (sy + sh), sw, sh);
      this.ctx.clip();
    }
    const projW = Math.max(1e-6, pRight - pLeft);
    const scaleX = vw / projW;
    if (Math.abs(scaleX - 1.0) > 1e-6 || Math.abs(vx) > 1e-6 || Math.abs(pLeft) > 1e-6) {
      this.ctx.translate(vx - pLeft * scaleX, 0);
      this.ctx.scale(scaleX, 1);
    }
  }

  drawLine(x1, y1, x2, y2, r, g, b, a, width) {
    const ctx = this.ctx;
    ctx.strokeStyle = this._rgba(r, g, b, a);
    ctx.lineWidth = width;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }

  drawEllipse(cx, cy, rx, ry, tiltRad, r, g, b, a, filled, borderWidth) {
    if (rx <= 0 || ry <= 0) return;
    const ctx = this.ctx;
    ctx.beginPath();
    ctx.ellipse(cx, cy, rx, ry, tiltRad, 0, Math.PI * 2);
    if (filled) {
      ctx.fillStyle = this._rgba(r, g, b, a);
      ctx.fill();
    } else {
      ctx.strokeStyle = this._rgba(r, g, b, a);
      ctx.lineWidth = borderWidth;
      ctx.stroke();
    }
  }

  drawArcFilled(cx, cy, rx, ry, tiltRad, startRad, endRad, r, g, b, a) {
    if (rx <= 0 || ry <= 0) return;
    const ctx = this.ctx;
    ctx.fillStyle = this._rgba(r, g, b, a);
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.ellipse(cx, cy, rx, ry, tiltRad, startRad, endRad, true);
    ctx.closePath();
    ctx.fill();
  }

  drawRectFilled(cx, cy, w, h, tiltRad, r, g, b, a) {
    if (w <= 0 || h <= 0) return;
    const ctx = this.ctx;
    ctx.fillStyle = this._rgba(r, g, b, a);
    if (Math.abs(tiltRad) < 1e-6) {
      ctx.fillRect(cx - w * 0.5, cy - h * 0.5, w, h);
      return;
    }
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(tiltRad);
    ctx.fillRect(-w * 0.5, -h * 0.5, w, h);
    ctx.restore();
  }

  drawPolygonFilled(flatPoints, r, g, b, a) {
    const n = flatPoints.length;
    if (n < 6) return;
    const ctx = this.ctx;
    ctx.fillStyle = this._rgba(r, g, b, a);
    ctx.beginPath();
    ctx.moveTo(flatPoints[0], flatPoints[1]);
    for (let i = 2; i < n; i += 2) {
      ctx.lineTo(flatPoints[i], flatPoints[i + 1]);
    }
    ctx.closePath();
    ctx.fill();
  }

  drawTexture(image, cx, cy, w, h, angleRad, alphaNorm) {
    if (!image || w <= 0 || h <= 0) return;
    const ctx = this.ctx;
    ctx.save();
    ctx.globalAlpha = alphaNorm;
    if (Math.abs(angleRad) < 1e-6) {
      ctx.drawImage(image, cx - w * 0.5, cy - h * 0.5, w, h);
    } else {
      ctx.translate(cx, cy);
      ctx.rotate(angleRad);
      ctx.drawImage(image, -w * 0.5, -h * 0.5, w, h);
    }
    ctx.restore();
  }

  drawText(text, x, y, fontCss, r, g, b, a, align, baseline) {
    const ctx = this.ctx;
    ctx.font = fontCss;
    ctx.fillStyle = this._rgba(r, g, b, a);
    ctx.textAlign = align;
    ctx.textBaseline = baseline;
    ctx.fillText(text, x, y);
  }

  measureText(text, fontCss) {
    const ctx = this.ctx;
    ctx.font = fontCss;
    return ctx.measureText(text).width;
  }

  clientToArcade(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return [0, 0];
    const ax = ((clientX - rect.left) / rect.width) * this.logicalWidth;
    const ay = this.logicalHeight - ((clientY - rect.top) / rect.height) * this.logicalHeight;
    return [ax, ay];
  }
}
