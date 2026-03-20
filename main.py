"""
IMG ↔ PDF Converter  v3.0
──────────────────────────
Tab 1 – Images → PDF   : add / reorder images, pick page size, merge to PDF
Tab 2 – PDF  → Images  : extract pages as JPG / PNG / BMP / TIFF / WEBP

Install deps:
    pip install img2pdf pillow pypdf pdf2image
    # pdf2image also needs poppler:
    #   Windows → https://github.com/oschwartz10612/poppler-windows/releases
    #   macOS   → brew install poppler
    #   Linux   → sudo apt install poppler-utils
"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk, simpledialog
import os, threading
from PIL import Image, ImageTk

try:
    import img2pdf
except ImportError:
    img2pdf = None

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

# ── Palette ───────────────────────────────────────────────────────────────────
BG      = "#0d0d10"
PANEL   = "#14141a"
CARD    = "#1c1c26"
CARD2   = "#202030"
BORDER  = "#2a2a3c"
ACCENT  = "#e8c44a"
ACCENT2 = "#b89830"
BLUE    = "#5b9cf6"
BLUE2   = "#3a7de0"
GREEN   = "#3dd68c"
RED     = "#f06060"
TEXT    = "#ececf5"
DIM     = "#68688a"

FN      = ("Consolas", 10)
FN_SM   = ("Consolas", 9)
FN_BIG  = ("Consolas", 13, "bold")
FN_HEAD = ("Consolas", 18, "bold")
FN_MONO = ("Courier New", 9)

THUMB_W, THUMB_H = 80, 96

_PAGE_SIZES = {
    "Auto (fit image)":   None,
    "A4  210x297 mm":     None,
    "A3  297x420 mm":     None,
    "Letter 8.5x11 in":   None,
    "Legal 8.5x14 in":    None,
    "A5  148x210 mm":     None,
}
if img2pdf:
    _PAGE_SIZES = {
        "Auto (fit image)":   None,
        "A4  210x297 mm":     (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297)),
        "A3  297x420 mm":     (img2pdf.mm_to_pt(297), img2pdf.mm_to_pt(420)),
        "Letter 8.5x11 in":   (img2pdf.in_to_pt(8.5),  img2pdf.in_to_pt(11)),
        "Legal 8.5x14 in":    (img2pdf.in_to_pt(8.5),  img2pdf.in_to_pt(14)),
        "A5  148x210 mm":     (img2pdf.mm_to_pt(148), img2pdf.mm_to_pt(210)),
    }

IMG_FMTS = {
    "JPEG  (.jpg)":  ("jpg",  "JPEG"),
    "PNG   (.png)":  ("png",  "PNG"),
    "BMP   (.bmp)":  ("bmp",  "BMP"),
    "TIFF  (.tiff)": ("tiff", "TIFF"),
    "WEBP  (.webp)": ("webp", "WEBP"),
}

# ── Helpers ───────────────────────────────────────────────────────────────────
def fmt_bytes(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"

def flat_btn(parent, text, cmd, bg=CARD2, fg=TEXT, hover_bg=None, **kw):
    hbg = hover_bg or ACCENT2
    kw.setdefault("font", FN)
    b = tk.Button(parent, text=text, command=cmd,
                  bg=bg, fg=fg, relief="flat", cursor="hand2",
                  activebackground=hbg, activeforeground=BG,
                  padx=10, pady=5, bd=0, **kw)
    b.bind("<Enter>", lambda e: b.config(bg=hbg,  fg=BG))
    b.bind("<Leave>", lambda e: b.config(bg=bg,   fg=fg))
    return b


# ══════════════════════════════════════════════════════════════════════════════
#  TAB 1 – Images → PDF
# ══════════════════════════════════════════════════════════════════════════════
class ImgToPDFTab(tk.Frame):
    def __init__(self, master, status_cb):
        super().__init__(master, bg=BG)
        self.status = status_cb
        self.items: list[dict] = []
        self._sel: int | None = None
        self._thumb_refs: list = []
        self._build()

    # ── build ─────────────────────────────────────────────────────────────────
    def _build(self):
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=16, pady=(14, 6))

        flat_btn(top, "＋ Add Images", self._add,
                 bg=ACCENT, fg=BG, hover_bg=ACCENT2).pack(side="left", padx=(0, 6))
        flat_btn(top, "✕ Remove",     self._remove).pack(side="left", padx=(0, 4))
        flat_btn(top, "⬆ Up",         lambda: self._move(-1)).pack(side="left", padx=(0, 4))
        flat_btn(top, "⬇ Down",       lambda: self._move( 1)).pack(side="left", padx=(0, 8))
        flat_btn(top, "⟳ Clear All",  self._clear,
                 bg=CARD2, fg=RED, hover_bg=RED).pack(side="left")
        flat_btn(top, "⬛  Convert → PDF", self._start_convert,
                 bg=ACCENT, fg=BG, hover_bg=ACCENT2,
                 font=("Consolas", 10, "bold")).pack(side="right")

        # options strip
        opts = tk.Frame(self, bg=PANEL, highlightthickness=1,
                        highlightbackground=BORDER)
        opts.pack(fill="x", padx=16, pady=(0, 8))

        tk.Label(opts, text="Page size:", font=FN_SM,
                 fg=DIM, bg=PANEL, padx=10).pack(side="left", pady=8)
        self._page_var = tk.StringVar(value=list(_PAGE_SIZES)[0])
        ttk.Combobox(opts, textvariable=self._page_var,
                     values=list(_PAGE_SIZES), state="readonly",
                     width=20, font=FN_SM).pack(side="left", padx=(0, 20))

        tk.Label(opts, text="DPI:", font=FN_SM, fg=DIM, bg=PANEL).pack(side="left")
        self._dpi_var = tk.StringVar(value="150")
        tk.Spinbox(opts, textvariable=self._dpi_var, from_=72, to=600,
                   increment=1, width=6, font=FN_SM,
                   bg=CARD, fg=TEXT, buttonbackground=CARD2,
                   relief="flat", highlightthickness=0).pack(side="left", padx=(4, 20))

        self._margin_var = tk.BooleanVar(value=False)
        tk.Checkbutton(opts, text="10 pt margins", variable=self._margin_var,
                       bg=PANEL, fg=TEXT, selectcolor=BG,
                       activebackground=PANEL, font=FN_SM).pack(side="left")

        self._count_lbl = tk.Label(opts, text="", font=FN_SM,
                                   fg=ACCENT, bg=PANEL)
        self._count_lbl.pack(side="right", padx=10)

        # thumbnail canvas
        frm = tk.Frame(self, bg=CARD, highlightthickness=1,
                       highlightbackground=BORDER)
        frm.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        frm.columnconfigure(0, weight=1)
        frm.rowconfigure(0, weight=1)

        self._canvas = tk.Canvas(frm, bg=CARD, highlightthickness=0, bd=0)
        sb = tk.Scrollbar(frm, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=sb.set)
        self._canvas.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")

        self._tframe = tk.Frame(self._canvas, bg=CARD)
        self._cwin   = self._canvas.create_window((0, 0),
                                                   window=self._tframe, anchor="nw")
        self._tframe.bind("<Configure>",
            lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>",
            lambda e: self._canvas.itemconfig(self._cwin, width=e.width))
        self._canvas.bind("<MouseWheel>",
            lambda e: self._canvas.yview_scroll(int(-e.delta / 120), "units"))

        self._refresh()

    # ── list management ───────────────────────────────────────────────────────
    def _add(self):
        paths = filedialog.askopenfilenames(
            title="Select Images",
            filetypes=[("Images",
                        "*.jpg *.jpeg *.png *.bmp *.tiff *.tif *.webp *.gif")])
        existing = {d["path"] for d in self.items}
        added = 0
        for p in paths:
            if p not in existing:
                self.items.append({"path": p,
                                   "name": os.path.basename(p),
                                   "size": os.path.getsize(p)})
                added += 1
        if added:
            self._refresh()
            self.status(f"Added {added} image(s).  Total: {len(self.items)}", "ok")

    def _remove(self):
        if self._sel is None:
            self.status("Select an item first.", "warn"); return
        name = self.items[self._sel]["name"]
        self.items.pop(self._sel)
        self._sel = None
        self._refresh()
        self.status(f"Removed: {name}", "ok")

    def _clear(self):
        if not self.items: return
        if messagebox.askyesno("Clear All", "Remove all images?"):
            self.items.clear(); self._sel = None
            self._refresh(); self.status("Cleared.", "ok")

    def _move(self, d):
        i = self._sel
        if i is None:
            self.status("Select an item first.", "warn"); return
        j = i + d
        if 0 <= j < len(self.items):
            self.items[i], self.items[j] = self.items[j], self.items[i]
            self._sel = j
            self._refresh()

    # ── thumbnails ────────────────────────────────────────────────────────────
    def _refresh(self):
        for w in self._tframe.winfo_children():
            w.destroy()
        self._thumb_refs.clear()

        n = len(self.items)
        self._count_lbl.config(
            text=f"{n} image{'s' if n != 1 else ''}" if n else "")

        if not self.items:
            tk.Label(self._tframe,
                     text="No images added.\nClick  ＋ Add Images  to begin.",
                     font=FN, fg=DIM, bg=CARD, justify="center",
                     pady=50).pack()
            return

        cw   = max(self._canvas.winfo_width(), 200)
        COLS = max(1, cw // (THUMB_W + 14))

        for idx, item in enumerate(self.items):
            row, col = divmod(idx, COLS)
            self._make_cell(idx, item, row, col)

    def _make_cell(self, idx, item, row, col):
        sel    = idx == self._sel
        cbg    = ACCENT2 if sel else CARD2
        hbord  = ACCENT  if sel else BORDER

        cell = tk.Frame(self._tframe, bg=cbg,
                        highlightthickness=2,
                        highlightbackground=hbord,
                        cursor="hand2")
        cell.grid(row=row, column=col, padx=5, pady=5, sticky="n")
        cell._idx = idx

        try:
            pil   = Image.open(item["path"])
            pil.thumbnail((THUMB_W, THUMB_H), Image.LANCZOS)
            photo = ImageTk.PhotoImage(pil)
            self._thumb_refs.append(photo)
            img_lbl = tk.Label(cell, image=photo, bg=cbg,
                               width=THUMB_W, height=THUMB_H)
        except Exception:
            img_lbl = tk.Label(cell, text="?", font=FN_BIG,
                               bg=cbg, fg=DIM,
                               width=10, height=7)
        img_lbl.pack(padx=4, pady=(4, 2))

        badge = tk.Frame(cell, bg=cbg)
        badge.pack(fill="x", padx=4, pady=(0, 4))
        tk.Label(badge, text=f"#{idx+1}", font=("Consolas", "8", "bold"),
                 fg=ACCENT, bg=cbg).pack(side="left")
        name  = item["name"]
        short = name[:10] + "…" if len(name) > 12 else name
        tk.Label(badge, text=short, font=("Consolas", "8"),
                 fg=DIM, bg=cbg).pack(side="left", padx=3)
        size_s = fmt_bytes(item["size"])
        tk.Label(badge, text=size_s, font=("Consolas", "8"),
                 fg=DIM, bg=cbg).pack(side="right")

        def on_click(e, i=idx):
            self._sel = i
            self._refresh()

        for w in [cell, img_lbl, badge] + list(badge.winfo_children()):
            w.bind("<Button-1>", on_click)

    # ── convert ───────────────────────────────────────────────────────────────
    def _start_convert(self):
        if not img2pdf:
            messagebox.showerror("Missing", "pip install img2pdf"); return
        if not self.items:
            messagebox.showerror("No images", "Add at least one image."); return
        out = filedialog.asksaveasfilename(
            title="Save PDF as…",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")])
        if not out: return
        threading.Thread(target=self._convert, args=(out,), daemon=True).start()

    def _convert(self, out):
        self.status("Converting…", "info")
        try:
            paths   = [d["path"] for d in self.items]
            psize   = _PAGE_SIZES.get(self._page_var.get())
            margin  = 10 if self._margin_var.get() else 0

            if psize:
                layout    = img2pdf.get_layout_fun(
                    pagesize=psize,
                    fit=img2pdf.FitMode.into,
                    border=margin)
                pdf_bytes = img2pdf.convert(paths, layout_fun=layout)
            else:
                pdf_bytes = img2pdf.convert(paths)

            with open(out, "wb") as f:
                f.write(pdf_bytes)

            kb   = os.path.getsize(out) / 1024
            base = os.path.basename(out)
            self.status(
                f"✔ Saved: {base}  ({len(paths)} pages, {kb:.1f} KB)", "ok")
            self.after(0, lambda: messagebox.showinfo(
                "Done",
                f"PDF created!\n\n"
                f"Pages  : {len(paths)}\n"
                f"Size   : {kb:.1f} KB\n"
                f"Output : {out}"))
        except Exception as e:
            self.status(f"Error: {e}", "err")
            self.after(0, lambda m=str(e): messagebox.showerror("Failed", m))


# ══════════════════════════════════════════════════════════════════════════════
#  TAB 2 – PDF → Images
# ══════════════════════════════════════════════════════════════════════════════
class PDFToImgTab(tk.Frame):

    _WIN_HINTS = [
        r"C:\poppler\Library\bin",
        r"C:\poppler\bin",
        r"C:\Program Files\poppler\Library\bin",
        r"C:\Program Files\poppler\bin",
        r"C:\Program Files (x86)\poppler\bin",
    ]

    def __init__(self, master, status_cb):
        super().__init__(master, bg=BG)
        self.status       = status_cb
        self._pdf_path: str | None = None
        self._total_pages = 0
        self._prev_refs: list = []
        self._out_folder: str | None = None
        self._poppler_var = tk.StringVar(value=self._autodetect_poppler())
        self._build()

    @classmethod
    def _autodetect_poppler(cls) -> str:
        import shutil
        if shutil.which("pdftoppm"):
            return ""   # already on PATH
        for hint in cls._WIN_HINTS:
            if os.path.isfile(os.path.join(hint, "pdftoppm.exe")):
                return hint
        return ""

    def _get_poppler_path(self):
        val = self._poppler_var.get().strip()
        return val if val else None

    # ── build ─────────────────────────────────────────────────────────────────
    def _build(self):
        # source row
        src = tk.Frame(self, bg=PANEL, highlightthickness=1,
                       highlightbackground=BORDER)
        src.pack(fill="x", padx=16, pady=(14, 8))
        tk.Label(src, text="PDF File:", font=FN_SM,
                 fg=DIM, bg=PANEL, padx=10).pack(side="left", pady=8)
        self._path_var = tk.StringVar(value="No file selected")
        tk.Label(src, textvariable=self._path_var, font=FN_SM,
                 fg=TEXT, bg=PANEL, anchor="w").pack(side="left", fill="x", expand=True)
        flat_btn(src, "Browse…", self._browse_pdf,
                 bg=BLUE, fg=BG, hover_bg=BLUE2,
                 font=("Consolas", "10", "bold")).pack(side="right", padx=10, pady=6)

        # poppler path row
        prow = tk.Frame(self, bg=PANEL, highlightthickness=1,
                        highlightbackground=BORDER)
        prow.pack(fill="x", padx=16, pady=(0, 4))
        tk.Label(prow, text="Poppler bin:", font=FN_SM,
                 fg=DIM, bg=PANEL, padx=10).pack(side="left", pady=6)
        pop_status = "" if self._poppler_var.get() or __import__("shutil").which("pdftoppm") \
                     else "  ⚠ Not found — browse to poppler\\bin folder"
        self._pop_hint = tk.Label(prow, text=pop_status, font=("Consolas","8"),
                                  fg=ACCENT, bg=PANEL)
        self._pop_hint.pack(side="left")
        flat_btn(prow, "Browse…", self._browse_poppler,
                 bg=CARD2, fg=TEXT, hover_bg=BLUE).pack(side="right", padx=10, pady=4)
        tk.Entry(prow, textvariable=self._poppler_var, width=32,
                 font=FN_SM, bg=CARD, fg=TEXT, insertbackground=TEXT,
                 relief="flat", highlightthickness=1,
                 highlightbackground=BORDER).pack(side="right", padx=(0,6), pady=4)

        # options strip
        opts = tk.Frame(self, bg=PANEL, highlightthickness=1,
                        highlightbackground=BORDER)
        opts.pack(fill="x", padx=16, pady=(0, 8))

        tk.Label(opts, text="Format:", font=FN_SM,
                 fg=DIM, bg=PANEL, padx=10).pack(side="left", pady=8)
        self._fmt_var = tk.StringVar(value=list(IMG_FMTS)[0])
        ttk.Combobox(opts, textvariable=self._fmt_var,
                     values=list(IMG_FMTS), state="readonly",
                     width=14, font=FN_SM).pack(side="left", padx=(0, 20))

        tk.Label(opts, text="DPI:", font=FN_SM, fg=DIM, bg=PANEL).pack(side="left")
        self._dpi_var = tk.StringVar(value="150")
        tk.Spinbox(opts, textvariable=self._dpi_var, from_=72, to=600,
                   increment=1, width=6, font=FN_SM,
                   bg=CARD, fg=TEXT, buttonbackground=CARD2,
                   relief="flat", highlightthickness=0).pack(side="left", padx=(4, 20))

        tk.Label(opts, text="Pages:", font=FN_SM, fg=DIM, bg=PANEL).pack(side="left")
        self._range_var = tk.StringVar(value="all")
        tk.Entry(opts, textvariable=self._range_var, width=16,
                 font=FN_SM, bg=CARD, fg=TEXT,
                 insertbackground=TEXT, relief="flat",
                 highlightthickness=1,
                 highlightbackground=BORDER).pack(side="left", padx=(4, 6))
        tk.Label(opts, text="e.g. 1-5, 7  or 'all'",
                 font=("Consolas", "8"), fg=DIM, bg=PANEL).pack(side="left")

        tk.Label(opts, text="Quality:", font=FN_SM, fg=DIM, bg=PANEL,
                 padx=10).pack(side="left")
        self._quality_var = tk.IntVar(value=92)
        tk.Scale(opts, variable=self._quality_var, from_=50, to=100,
                 orient="horizontal", length=80, bg=PANEL, fg=TEXT,
                 troughcolor=CARD2, highlightthickness=0,
                 font=("Consolas", "8"), showvalue=True,
                 activebackground=ACCENT).pack(side="left")

        # output folder row
        orow = tk.Frame(self, bg=PANEL, highlightthickness=1,
                        highlightbackground=BORDER)
        orow.pack(fill="x", padx=16, pady=(0, 8))
        tk.Label(orow, text="Output folder:", font=FN_SM,
                 fg=DIM, bg=PANEL, padx=10).pack(side="left", pady=8)
        self._out_var = tk.StringVar(value="Same as PDF")
        tk.Label(orow, textvariable=self._out_var, font=FN_SM,
                 fg=TEXT, bg=PANEL, anchor="w").pack(side="left", fill="x", expand=True)
        flat_btn(orow, "Choose…", self._browse_out,
                 bg=CARD2, fg=TEXT, hover_bg=BLUE).pack(side="right", padx=10, pady=6)

        # action row
        act = tk.Frame(self, bg=BG)
        act.pack(fill="x", padx=16, pady=(0, 8))
        flat_btn(act, "⬛  Extract All Pages",
                 self._start_extract,
                 bg=BLUE, fg=BG, hover_bg=BLUE2,
                 font=("Consolas", "10", "bold")).pack(side="left")
        flat_btn(act, "⬛  Extract Single Page…",
                 self._extract_single,
                 bg=CARD2, fg=TEXT, hover_bg=BLUE).pack(side="left", padx=10)
        flat_btn(act, "⬛  Preview Page…",
                 self._preview_page,
                 bg=CARD2, fg=TEXT, hover_bg=ACCENT).pack(side="left")

        self._info_lbl = tk.Label(act, text="", font=FN_SM, fg=ACCENT, bg=BG)
        self._info_lbl.pack(side="right", padx=10)

        # preview canvas
        pfrm = tk.Frame(self, bg=CARD, highlightthickness=1,
                        highlightbackground=BORDER)
        pfrm.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        pfrm.columnconfigure(0, weight=1)
        pfrm.rowconfigure(0, weight=1)

        self._prev_canvas = tk.Canvas(pfrm, bg=CARD,
                                       highlightthickness=0, bd=0)
        psb = tk.Scrollbar(pfrm, orient="vertical",
                            command=self._prev_canvas.yview)
        self._prev_canvas.configure(yscrollcommand=psb.set)
        self._prev_canvas.grid(row=0, column=0, sticky="nsew")
        psb.grid(row=0, column=1, sticky="ns")

        self._pframe = tk.Frame(self._prev_canvas, bg=CARD)
        self._pcwin  = self._prev_canvas.create_window(
            (0, 0), window=self._pframe, anchor="nw")
        self._pframe.bind("<Configure>",
            lambda e: self._prev_canvas.configure(
                scrollregion=self._prev_canvas.bbox("all")))
        self._prev_canvas.bind("<Configure>",
            lambda e: self._prev_canvas.itemconfig(self._pcwin, width=e.width))
        self._prev_canvas.bind("<MouseWheel>",
            lambda e: self._prev_canvas.yview_scroll(int(-e.delta / 120), "units"))

        tk.Label(self._pframe,
                 text="Open a PDF to see page previews here.\n"
                      "(Requires pdf2image + poppler for thumbnails.)",
                 font=FN, fg=DIM, bg=CARD, justify="center",
                 pady=40).pack()

    # ── helpers ───────────────────────────────────────────────────────────────
    def _browse_pdf(self):
        p = filedialog.askopenfilename(
            title="Select PDF", filetypes=[("PDF files", "*.pdf")])
        if not p: return
        self._pdf_path    = p
        self._out_folder  = os.path.dirname(p)
        self._path_var.set(os.path.basename(p))
        self._out_var.set(self._out_folder)
        self.status(f"Loaded: {os.path.basename(p)}", "ok")
        threading.Thread(target=self._load_previews, daemon=True).start()

    def _browse_poppler(self):
        d = filedialog.askdirectory(title="Select Poppler bin folder (contains pdftoppm.exe)")
        if d:
            self._poppler_var.set(d)
            self._pop_hint.config(text="  ✔ Set", fg=GREEN)

    def _browse_out(self):
        d = filedialog.askdirectory(title="Select Output Folder")
        if d:
            self._out_folder = d
            self._out_var.set(d)

    def _load_previews(self):
        try:
            if not PdfReader:
                self.status("pip install pypdf", "err"); return
            reader = PdfReader(self._pdf_path)
            self._total_pages = len(reader.pages)
            self.after(0, lambda n=self._total_pages:
                self._info_lbl.config(text=f"{n} page{'s' if n!=1 else ''}"))

            try:
                from pdf2image import convert_from_path
                imgs = convert_from_path(
                    self._pdf_path, dpi=60,
                    first_page=1,
                    last_page=min(self._total_pages, 16),
                    poppler_path=self._get_poppler_path())
                self.after(0, lambda i=imgs: self._show_previews(i))
            except Exception:
                self.after(0, self._show_no_preview)
        except Exception as e:
            self.status(f"Error reading PDF: {e}", "err")

    def _show_previews(self, imgs):
        for w in self._pframe.winfo_children():
            w.destroy()
        self._prev_refs.clear()
        COLS = max(1, (self._prev_canvas.winfo_width() - 12) // 130) or 4
        for pg, img in enumerate(imgs):
            img.thumbnail((110, 140), Image.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            self._prev_refs.append(photo)
            row, col = divmod(pg, COLS)
            cell = tk.Frame(self._pframe, bg=CARD2,
                            highlightthickness=1,
                            highlightbackground=BORDER)
            cell.grid(row=row, column=col, padx=5, pady=5)
            tk.Label(cell, image=photo, bg=CARD2,
                     width=110, height=140).pack()
            tk.Label(cell, text=f"p.{pg+1}", font=("Consolas", "8"),
                     fg=DIM, bg=CARD2).pack(pady=(0, 3))

    def _show_no_preview(self):
        for w in self._pframe.winfo_children():
            w.destroy()
        tk.Label(self._pframe,
                 text=f"PDF loaded  ({self._total_pages} pages).\n\n"
                      "Install pdf2image + poppler for visual previews.\n"
                      "Extraction still works without them.",
                 font=FN, fg=DIM, bg=CARD, justify="center",
                 pady=40).pack()

    # ── page range ────────────────────────────────────────────────────────────
    def _parse_range(self, total) -> list[int]:
        raw = self._range_var.get().strip().lower()
        if raw in ("", "all"):
            return list(range(1, total + 1))
        pages: set[int] = set()
        for part in raw.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                pages.update(range(int(a), int(b) + 1))
            else:
                pages.add(int(part))
        return sorted(p for p in pages if 1 <= p <= total)

    # ── extract ───────────────────────────────────────────────────────────────
    def _start_extract(self):
        if not self._pdf_path:
            messagebox.showerror("No PDF", "Browse a PDF first."); return
        threading.Thread(target=self._extract, daemon=True).start()

    def _extract(self):
        try:
            from pdf2image import convert_from_path
        except ImportError:
            self.after(0, lambda: messagebox.showerror(
                "Missing library", "pip install pdf2image")); return

        try:
            if not PdfReader:
                messagebox.showerror("Missing", "pip install pypdf"); return
            dpi      = int(self._dpi_var.get())
            fmt_key  = self._fmt_var.get()
            ext, fmt = IMG_FMTS[fmt_key]
            out_dir  = self._out_folder or os.path.dirname(self._pdf_path)
            os.makedirs(out_dir, exist_ok=True)
            base     = os.path.splitext(os.path.basename(self._pdf_path))[0]
            total    = len(PdfReader(self._pdf_path).pages)
            pages    = self._parse_range(total)
            quality  = self._quality_var.get() if fmt == "JPEG" else None
            ppath    = self._get_poppler_path()

            self.status(f"Extracting {len(pages)} page(s) at {dpi} DPI…", "info")
            saved = []
            for pg in pages:
                imgs = convert_from_path(
                    self._pdf_path, dpi=dpi,
                    first_page=pg, last_page=pg,
                    poppler_path=ppath)
                img = imgs[0]
                if fmt in ("JPEG", "BMP") and img.mode == "RGBA":
                    img = img.convert("RGB")
                fname = f"{base}_page{pg:04d}.{ext}"
                fpath = os.path.join(out_dir, fname)
                kw = {"quality": quality, "optimize": True} if quality else {}
                img.save(fpath, fmt, **kw)
                saved.append(fpath)
                self.status(f"Saved page {pg} / {pages[-1]}…", "info")

            self.status(f"✔ {len(saved)} image(s) → {out_dir}", "ok")
            self.after(0, lambda: messagebox.showinfo(
                "Done",
                f"Extracted {len(saved)} page(s)\n\n"
                f"Format  : {fmt_key.strip()}\n"
                f"DPI     : {dpi}\n"
                f"Folder  : {out_dir}"))
        except Exception as e:
            msg = str(e)
            if "poppler" in msg.lower() or "pdftoppm" in msg.lower() or "PATH" in msg:
                msg = ("Poppler not found.\n\n"
                       "1. Download from:\n"
                       "   https://github.com/oschwartz10612/poppler-windows/releases\n\n"
                       "2. Extract the zip, then paste the path to the\n"
                       "   'Library\\bin' folder into the Poppler bin field.")
            self.status(f"Error: {str(e)}", "err")
            self.after(0, lambda m=msg: messagebox.showerror("Failed", m))

    def _extract_single(self):
        if not self._pdf_path:
            messagebox.showerror("No PDF", "Browse a PDF first."); return
        if not PdfReader:
            messagebox.showerror("Missing", "pip install pypdf"); return
        total = len(PdfReader(self._pdf_path).pages)

        win = tk.Toplevel(self)
        win.title("Extract Single Page")
        win.configure(bg=BG)
        win.geometry("300x150")
        win.resizable(False, False)

        tk.Label(win, text=f"Page number (1 – {total}):",
                 font=FN, fg=TEXT, bg=BG).pack(pady=(20, 6))
        pg_var = tk.IntVar(value=1)
        tk.Spinbox(win, textvariable=pg_var, from_=1, to=total,
                   width=6, font=FN, bg=CARD, fg=TEXT,
                   buttonbackground=CARD2, relief="flat").pack()

        def go():
            self._range_var.set(str(pg_var.get()))
            win.destroy()
            self._start_extract()

        flat_btn(win, "Extract →", go, bg=BLUE, fg=BG, hover_bg=BLUE2).pack(pady=14)

    def _preview_page(self):
        try:
            from pdf2image import convert_from_path
        except ImportError:
            messagebox.showerror("Missing", "pip install pdf2image + poppler"); return
        if not self._pdf_path:
            messagebox.showerror("No PDF", "Browse a PDF first."); return
        if not PdfReader:
            messagebox.showerror("Missing", "pip install pypdf"); return

        total = len(PdfReader(self._pdf_path).pages)
        pg = simpledialog.askinteger(
            "Preview", f"Enter page number (1 – {total}):",
            minvalue=1, maxvalue=total)
        if not pg: return

        def load():
            try:
                imgs  = convert_from_path(
                    self._pdf_path, dpi=120,
                    first_page=pg, last_page=pg,
                    poppler_path=self._get_poppler_path())
                pil   = imgs[0]
                pil.thumbnail((620, 860), Image.LANCZOS)
                photo = ImageTk.PhotoImage(pil)
                win   = tk.Toplevel(self)
                win.title(f"Preview – Page {pg} of {total}")
                win.configure(bg=BG)
                lbl   = tk.Label(win, image=photo, bg=BG)
                lbl.image = photo
                lbl.pack(padx=10, pady=10)
                tk.Label(win,
                         text=f"Page {pg} of {total}  ·  "
                              f"{os.path.basename(self._pdf_path)}",
                         font=FN_SM, fg=DIM, bg=BG).pack(pady=(0, 10))
            except Exception as e:
                messagebox.showerror("Preview failed", str(e))

        threading.Thread(target=load, daemon=True).start()


# ══════════════════════════════════════════════════════════════════════════════
#  Main Window
# ══════════════════════════════════════════════════════════════════════════════
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("IMG ↔ PDF Converter")
        self.geometry("920x700")
        self.minsize(720, 540)
        self.configure(bg=BG)
        self._dark_titlebar()
        self._build()

    def _dark_titlebar(self):
        try:
            from ctypes import windll, byref, sizeof, c_int
            hwnd = windll.user32.GetParent(self.winfo_id())
            windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, byref(c_int(1)), sizeof(c_int))
        except Exception:
            pass

    def _build(self):
        # header
        hdr = tk.Frame(self, bg=BG)
        hdr.pack(fill="x", padx=20, pady=(16, 0))
        tk.Label(hdr, text="IMG ↔ PDF", font=FN_HEAD,
                 fg=ACCENT, bg=BG).pack(side="left")
        tk.Label(hdr, text="  Converter", font=("Consolas", 15),
                 fg=DIM, bg=BG).pack(side="left", pady=2)
        tk.Label(hdr, text=" v3.0 ", font=FN_SM,
                 bg=ACCENT, fg=BG, padx=4, pady=2).pack(side="right", pady=6)

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", padx=20, pady=8)

        # tab strip
        self._tab_btns: list[tk.Button] = []
        self._tabs: list[tk.Frame] = []
        tab_row = tk.Frame(self, bg=BG)
        tab_row.pack(fill="x", padx=20, pady=(0, 4))

        tab_defs = [
            "🖼   Images → PDF",
            "📄   PDF → Images",
        ]
        for i, label in enumerate(tab_defs):
            b = tk.Button(tab_row, text=label,
                          font=("Consolas", "10", "bold"),
                          bg=CARD, fg=DIM, relief="flat",
                          cursor="hand2", padx=16, pady=8, bd=0,
                          command=lambda i=i: self._switch(i))
            b.pack(side="left", padx=(0, 4))
            self._tab_btns.append(b)

        self._tab1 = ImgToPDFTab(self, self._set_status)
        self._tab2 = PDFToImgTab(self, self._set_status)
        self._tabs  = [self._tab1, self._tab2]

        # status bar
        bar = tk.Frame(self, bg="#0a0a0d", height=28)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self._status_var = tk.StringVar(value="Ready.")
        self._status_lbl = tk.Label(bar, textvariable=self._status_var,
                                     font=FN_MONO, fg=DIM,
                                     bg="#0a0a0d", anchor="w")
        self._status_lbl.pack(side="left", padx=12, fill="y")

        s = ttk.Style(self); s.theme_use("default")
        s.configure("TProgressbar",
                    troughcolor=PANEL, background=ACCENT, thickness=5)

        self._switch(0)

    def _switch(self, idx: int):
        for i, (btn, tab) in enumerate(zip(self._tab_btns, self._tabs)):
            if i == idx:
                btn.config(bg=ACCENT, fg=BG)
                tab.pack(fill="both", expand=True)
            else:
                btn.config(bg=CARD, fg=DIM)
                tab.pack_forget()

    def _set_status(self, msg: str, kind: str = "ok"):
        colors = {"ok": GREEN, "err": RED, "warn": ACCENT, "info": BLUE}
        color  = colors.get(kind, DIM)
        self.after(0, lambda: (
            self._status_var.set(msg),
            self._status_lbl.config(fg=color)
        ))


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()
