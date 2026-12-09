"""Monochrome desktop frontend for RAW to jpeg."""
from __future__ import annotations
import sys, traceback, json, os, tempfile
from pathlib import Path
from dataclasses import dataclass
from platformdirs import user_data_dir
from PIL import Image
import cv2
from PySide6.QtCore import Qt, Signal, QObject, QThread, QSettings, QSize, QRectF, QPointF
from PySide6.QtGui import QImage, QPixmap, QPainter, QPen, QColor, QFont, QLinearGradient, QAction, QIcon
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QListWidget,QListWidgetItem,QFileDialog,QComboBox,QProgressBar,QMessageBox,QSplitter,QGraphicsView,QGraphicsScene,QAbstractItemView,QSpinBox,QDialog,QFormLayout,QDialogButtonBox,QFrame)
from engine import decode, baseline_array, render_array, save_jpeg, load_profile, metadata
from calibrate import resize

APP='RAW to jpeg'; DATA=Path(user_data_dir(APP,appauthor=False)); PROFILE=load_profile()
SUPPORTED={'.cr2','.jpg','.jpeg','.png','.tif','.tiff'}
STYLE='''
QWidget {background:#202020;color:#dedede;font-family:Segoe UI;font-size:13px;}
QMainWindow,QMenuBar {background:#1b1b1b;} QLabel#title {font-family:Consolas;font-size:28px;font-weight:600;} QLabel#sub {font-family:Consolas;color:#aaa;font-size:12px;} QLabel#caption {font-family:Consolas;color:#bcbcbc;} QFrame#deck {border:1px solid #555;border-radius:8px;background:#292929;} QFrame#deck QLabel {background:transparent;} QPushButton,QComboBox,QSpinBox {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #424242,stop:1 #2a2a2a);border:1px solid #686868;border-radius:5px;padding:9px 15px;font-family:Consolas;} QPushButton:hover,QComboBox:hover {border-color:#ccc;} QPushButton:pressed {background:#191919;} QPushButton:disabled {color:#777;border-color:#444;} QListWidget {background:#171717;border:1px solid #454545;outline:0;} QListWidget::item {padding:5px;border:1px solid transparent;} QListWidget::item:selected {background:#3b3b3b;border-color:#bcbcbc;} QGraphicsView {background:#404040;border:1px solid #666;border-radius:4px;} QProgressBar {border:1px solid #666;border-radius:3px;text-align:center;background:#252525;} QProgressBar::chunk {background:#aaa;} QSplitter::handle {background:#303030;} QMenu {background:#282828;} QMenu::item:selected {background:#555;} QScrollBar:vertical {background:#222;width:10px;} QScrollBar::handle:vertical {background:#666;min-height:24px;border-radius:4px;}
'''

def pix(rgb):
    h,w=rgb.shape[:2]; return QPixmap.fromImage(QImage(rgb.data,w,h,int(rgb.strides[0]),QImage.Format.Format_RGB888).copy())

def thumb(path):
    try:
        with Image.open(path) as im:
            im.thumbnail((120,80)); im=im.convert('RGB'); data=im.tobytes(); return QIcon(QPixmap.fromImage(QImage(data,im.width,im.height,im.width*3,QImage.Format.Format_RGB888).copy()))
    except Exception: return QIcon()

class Dial(QWidget):
    changed=Signal(str)
    def __init__(self):
        super().__init__();self.index=0;self.setMinimumSize(160,135);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.setAccessibleName('Style intensity');self.setToolTip('I: Reference / II: Enhanced / III: Stylized. Click or use arrow keys.')
    def set_index(self,i):
        i=max(0,min(2,i));
        if i!=self.index:self.index=i;self.update();self.changed.emit(self.value())
    def value(self):return ('I','II','III')[self.index]
    def mousePressEvent(self,e):self.set_index(min(2,int(e.position().x()*3/max(1,self.width()))));self.setFocus()
    def keyPressEvent(self,e):
        if e.key() in (Qt.Key.Key_Left,Qt.Key.Key_Down):self.set_index(self.index-1)
        elif e.key() in (Qt.Key.Key_Right,Qt.Key.Key_Up):self.set_index(self.index+1)
        else:super().keyPressEvent(e)
    def wheelEvent(self,e):self.set_index(self.index+(1 if e.angleDelta().y()>0 else -1));e.accept()
    def paintEvent(self,e):
        import math
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.translate(self.width()/2,self.height()/2+12);r=min(40,self.height()/3);p.setFont(QFont('Consolas',11));
        for i,ang in enumerate((-55,0,55)):
            a=math.radians(ang);x=(r+23)*math.sin(a);y=-(r+23)*math.cos(a);p.setPen(QColor('#fff' if i==self.index else '#aaa'));p.drawText(QRectF(x-20,y-18,40,18),Qt.AlignmentFlag.AlignCenter,('I','II','III')[i]);p.setBrush(QColor('#ddd' if i==self.index else '#888'));p.drawEllipse(QPointF(x,y+2),2.5,2.5)
        grad=QLinearGradient(-r,-r,r,r);grad.setColorAt(0,QColor('#666'));grad.setColorAt(.48,QColor('#303030'));grad.setColorAt(1,QColor('#171717'));p.setBrush(grad);p.setPen(QPen(QColor('#777'),2));p.drawEllipse(QPointF(0,0),r,r);p.setPen(QPen(QColor('#888'),1));
        for i in range(48):
            a=i*math.tau/48;p.drawLine(QPointF((r-4)*math.cos(a),(r-4)*math.sin(a)),QPointF(r*math.cos(a),r*math.sin(a)))
        a=math.radians((-55,0,55)[self.index]);p.setPen(QPen(QColor('#eee'),4));p.drawLine(QPointF((r-19)*math.sin(a),-(r-19)*math.cos(a)),QPointF((r-6)*math.sin(a),-(r-6)*math.cos(a)));p.end()

class View(QGraphicsView):
    moved=Signal(float,float,float)
    def __init__(self):
        super().__init__();self.setScene(QGraphicsScene(self));self.item=None;self.zoom=1.;self.syncing=False;self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag);self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse);self.horizontalScrollBar().valueChanged.connect(self.emit_view);self.verticalScrollBar().valueChanged.connect(self.emit_view)
    def show_pix(self,p=None):
        self.syncing=True;self.scene().clear();self.item=None;self.zoom=1.
        if p is not None:self.item=self.scene().addPixmap(p);self.scene().setSceneRect(self.item.boundingRect());self.fit()
        else:self.scene().setSceneRect(QRectF())
        self.syncing=False
    def fit(self):
        if self.item:self.resetTransform();self.fitInView(self.item,Qt.AspectRatioMode.KeepAspectRatio);self.zoom=1.
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if self.item and self.zoom==1:self.fit()
    def wheelEvent(self,e):
        if not self.item:return
        new=max(1,min(8,self.zoom*(1.25 if e.angleDelta().y()>0 else .8)));self.syncing=True;self.scale(new/self.zoom,new/self.zoom);self.zoom=new;self.syncing=False;self.emit_view();e.accept()
    def emit_view(self,*args):
        if self.item and not self.syncing:
            r=self.sceneRect();c=self.mapToScene(self.viewport().rect().center());self.moved.emit(self.zoom,c.x()/r.width(),c.y()/r.height())
    def sync(self,z,x,y):
        if not self.item:return
        self.syncing=True;self.fit();self.scale(z,z);self.zoom=z;r=self.sceneRect();self.centerOn(x*r.width(),y*r.height());self.syncing=False
    def mouseDoubleClickEvent(self,e):self.fit();self.emit_view()

@dataclass
class Entry:
    path:Path
    rendered:set

class Worker(QObject):
    preview=Signal(str,object,object,object); done=Signal(str,object); progress=Signal(int,int,str); finished=Signal(list); error=Signal(str)
    def __init__(self,mode,paths,level,out=None,quality=95):
        super().__init__();self.mode=mode;self.paths=paths;self.level=level;self.out=out;self.quality=quality;self.cancel=False
    def run(self):
        errors=[]
        try:
            for i,path in enumerate(self.paths):
                if self.cancel:break
                self.progress.emit(i,len(self.paths),path.name)
                try:
                    raw=decode(path)
                    if self.mode=='export':
                        rgb=render_array(raw,self.level,PROFILE); dest=self.out/f'{path.stem}_Lumix_{self.level}.jpg';n=2
                        while dest.exists() or dest.resolve()==path.resolve():dest=self.out/f'{path.stem}_Lumix_{self.level}_{n}.jpg';n+=1
                        fd,temp_name=tempfile.mkstemp(prefix='.render-',suffix='.part',dir=self.out);os.close(fd);temp=Path(temp_name)
                        try:save_jpeg(rgb,temp,path,self.quality);os.replace(temp,dest)
                        finally:temp.unlink(missing_ok=True)
                        self.done.emit(str(path),str(dest))
                    else:
                        dims=(raw.shape[1],raw.shape[0]);small=resize(raw,1600);base=baseline_array(small);rendered=render_array(small,self.level,PROFILE) if self.mode=='render' else None
                        self.preview.emit(str(path),base,rendered,dims)
                        if rendered is not None:self.done.emit(str(path),None)
                    del raw
                except Exception as ex:errors.append(f'{path.name}: {ex}')
                self.progress.emit(i+1,len(self.paths),path.name)
        finally:self.finished.emit(errors)

class Window(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle(APP);self.resize(1400,860);self.setMinimumSize(850,590);self.setAcceptDrops(True);self.entries={};self.cache={};self.thread=None;self.worker=None;self.mode=None;DATA.mkdir(parents=True,exist_ok=True);self.settings=QSettings(str(DATA/'settings.ini'),QSettings.Format.IniFormat);self.quality=int(self.settings.value('quality',95));self.out=Path(self.settings.value('output',str(Path.home()/'Pictures'/'RAW to jpeg')));self.pending=None
        root=QWidget();self.setCentralWidget(root);layout=QVBoxLayout(root);layout.setContentsMargins(12,10,12,10);layout.setSpacing(10)
        top=QHBoxLayout(); title=QLabel(APP);title.setObjectName('title');top.addWidget(title);sub=QLabel('A stylistic digital image rendering software.');sub.setObjectName('sub');sub.setWordWrap(True);top.addWidget(sub,1);self.settings_btn=QPushButton('Settings');self.settings_btn.clicked.connect(self.configure);top.addWidget(self.settings_btn);layout.addLayout(top)
        split=QSplitter();layout.addWidget(split,1);side=QWidget();sl=QVBoxLayout(side);sl.setContentsMargins(0,0,0,0);self.queue_label=QLabel('IMAGE QUEUE  0');sl.addWidget(self.queue_label);self.queue=QListWidget();self.queue.setIconSize(QSize(108,72));self.queue.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.queue.currentItemChanged.connect(self.select);sl.addWidget(self.queue,1);buttons=QHBoxLayout();self.add=QPushButton('+');self.add.clicked.connect(self.import_files);self.remove=QPushButton('−');self.remove.clicked.connect(self.remove_selected);buttons.addWidget(self.add);buttons.addWidget(self.remove);sl.addLayout(buttons);split.addWidget(side);side.setMinimumWidth(140)
        main=QWidget();ml=QVBoxLayout(main);ml.setContentsMargins(0,0,0,0);views=QHBoxLayout();self.original=View();self.rendered=View();self.original.moved.connect(self.rendered.sync);self.rendered.moved.connect(self.original.sync)
        for label,view in [('ORIGINAL (CR2)',self.original),('RENDERED (JPEG)',self.rendered)]:
            col=QVBoxLayout();cap=QLabel(label);cap.setObjectName('caption');col.addWidget(cap);col.addWidget(view,1);views.addLayout(col,1)
        ml.addLayout(views,1);deck=QFrame();deck.setObjectName('deck');dl=QHBoxLayout(deck);dl.setContentsMargins(18,8,18,8);pr=QVBoxLayout();pr.addWidget(QLabel('RENDERING PROFILE'));self.profile=QComboBox();self.profile.addItem('Lumix');pr.addWidget(self.profile);pr.addStretch();dl.addLayout(pr,1);di=QVBoxLayout();cap=QLabel('STYLE INTENSITY');cap.setAlignment(Qt.AlignmentFlag.AlignCenter);di.addWidget(cap);self.dial=Dial();di.addWidget(self.dial);self.level_label=QLabel('I — Reference');self.level_label.setAlignment(Qt.AlignmentFlag.AlignCenter);di.addWidget(self.level_label);self.dial.changed.connect(self.level_changed);dl.addLayout(di,1);actions=QVBoxLayout();row=QHBoxLayout();self.import_btn=QPushButton('IMPORT');self.render_btn=QPushButton('RENDER');self.export_btn=QPushButton('EXPORT');self.import_btn.clicked.connect(self.import_files);self.render_btn.clicked.connect(self.render_selected);self.export_btn.clicked.connect(self.export_selected);[row.addWidget(b) for b in (self.import_btn,self.render_btn,self.export_btn)];actions.addLayout(row);self.cancel_btn=QPushButton('Cancel processing');self.cancel_btn.clicked.connect(self.cancel);self.cancel_btn.hide();actions.addWidget(self.cancel_btn);dl.addLayout(actions,2);ml.addWidget(deck);split.addWidget(main);split.setSizes([190,1200]);split.setStretchFactor(1,1)
        bottom=QHBoxLayout();self.info=QLabel('Import a CR2 photograph to begin');self.info.setWordWrap(True);bottom.addWidget(self.info,1);self.progress=QProgressBar();self.progress.setMaximumWidth(160);self.progress.hide();bottom.addWidget(self.progress);self.status=QLabel('● READY');bottom.addWidget(self.status);layout.addLayout(bottom)
        menu=self.menuBar().addMenu('File');
        for name,slot in [('Import files…',self.import_files),('Import folder…',self.import_folder),('Export selected…',self.export_selected),('Export all rendered…',self.export_all),('Exit',self.close)]:
            a=QAction(name,self);a.triggered.connect(slot);menu.addAction(a)
        self.update_controls()
    def paths(self):return [Path(i.data(Qt.ItemDataRole.UserRole)) for i in self.queue.selectedItems()]
    def current(self):
        i=self.queue.currentItem();return i.data(Qt.ItemDataRole.UserRole) if i else None
    def import_files(self):
        if self.thread:return
        names,_=QFileDialog.getOpenFileNames(self,'Import photographs','','Photos (*.cr2 *.CR2 *.jpg *.jpeg *.png *.tif *.tiff)');self.add_paths([Path(n) for n in names])
    def import_folder(self):
        if self.thread:return
        name=QFileDialog.getExistingDirectory(self,'Import folder');
        if name:self.add_paths([Path(name)])
    def add_paths(self,paths):
        if self.thread:return
        files=[]
        for p in paths:files.extend(sorted(x for x in p.rglob('*') if x.is_file() and x.suffix.lower() in SUPPORTED) if p.is_dir() else [p])
        for p in files:
            if not p.is_file() or p.suffix.lower() not in SUPPORTED:continue
            p=p.resolve();key=str(p)
            if key in self.entries:continue
            self.entries[key]=Entry(p,set());item=QListWidgetItem(thumb(p),p.name);item.setData(Qt.ItemDataRole.UserRole,key);item.setToolTip(key);self.queue.addItem(item)
        self.queue_label.setText(f'IMAGE QUEUE  {len(self.entries)}');
        if not self.queue.currentItem() and self.queue.count():self.queue.setCurrentRow(0)
        self.update_controls()
    def remove_selected(self):
        if self.thread:return
        for i in self.queue.selectedItems():
            key=i.data(Qt.ItemDataRole.UserRole);self.entries.pop(key,None);self.cache.pop(key,None);self.queue.takeItem(self.queue.row(i))
        self.queue_label.setText(f'IMAGE QUEUE  {len(self.entries)}');self.update_controls()
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() and not self.thread:e.acceptProposedAction()
    def dropEvent(self,e):self.add_paths([Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]);e.acceptProposedAction()
    def select(self,*args):
        key=self.current();self.original.show_pix();self.rendered.show_pix()
        if not key:self.info.setText('Import a photograph to begin');return
        if key not in self.entries:return
        self.info.setText(Path(key).name);data=self.cache.get(key)
        if data:self.display(key,*data)
        if self.thread:self.pending=key;return
        if not data:self.start('render' if self.dial.value() in self.entries[key].rendered else 'preview',[Path(key)])
        elif self.dial.value() in self.entries[key].rendered and data[3]!=self.dial.value():self.start('render',[Path(key)])
    def display(self,key,base,render,dims,level):
        if key!=self.current():return
        self.original.show_pix(base);self.rendered.show_pix(render if level==self.dial.value() else None);self.info.setText(f'{Path(key).name}    |    {dims[0]} × {dims[1]}    |    {dims[0]*dims[1]/1e6:.1f} MP');
        try:
            ex=metadata(key);d=ex.get_ifd(34665);iso=d.get(34855);sh=d.get(33434);ap=d.get(33437);extra=[]
            if iso:extra.append(f'ISO {iso}')
            if sh:extra.append(f'{float(sh):.3g} s' if float(sh)>=1 else f'1/{round(1/float(sh))} s')
            if ap:extra.append(f'F/{float(ap):g}')
            if extra:self.info.setText(self.info.text()+'    |    '+'    '.join(extra))
        except Exception:pass
    def level_changed(self,level):
        self.level_label.setText({'I':'I — Reference','II':'II — Enhanced','III':'III — Stylized'}[level]);self.rendered.show_pix();key=self.current()
        if key and not self.thread:self.start('render',[Path(key)])
    def render_selected(self):
        paths=self.paths() or ([Path(self.current())] if self.current() else []);self.start('render',paths)
    def export_selected(self):self.export(self.paths() or ([Path(self.current())] if self.current() else []))
    def export_all(self):self.export([e.path for e in self.entries.values() if self.dial.value() in e.rendered])
    def export(self,paths):
        if self.thread or not paths:return
        unrendered=[p for p in paths if self.dial.value() not in self.entries[str(p)].rendered]
        if unrendered:QMessageBox.information(self,APP,'Render all selected photographs at this intensity before exporting.');return
        paths=list(paths)
        if not paths:QMessageBox.information(self,APP,'Render the photographs at the selected intensity before exporting.');return
        folder=QFileDialog.getExistingDirectory(self,'Export JPEGs',str(self.out if self.out.exists() else Path.home()))
        if folder:self.out=Path(folder);self.settings.setValue('output',str(self.out));self.start('export',paths)
    def start(self,mode,paths):
        if self.thread or not paths:return
        self.mode=mode;self.joblevel=self.dial.value();self.thread=QThread(self);self.worker=Worker(mode,paths,self.joblevel,self.out,self.quality);self.worker.moveToThread(self.thread);self.thread.started.connect(self.worker.run);self.worker.preview.connect(self.on_preview);self.worker.done.connect(self.on_done);self.worker.progress.connect(self.on_progress);self.worker.finished.connect(self.on_finish);self.worker.finished.connect(self.thread.quit);self.worker.finished.connect(self.worker.deleteLater);self.thread.finished.connect(self.cleanup);self.thread.finished.connect(self.thread.deleteLater);self.progress.show();self.cancel_btn.show();self.update_controls();self.thread.start()
    def on_preview(self,key,base,render,dims):
        if key not in self.entries:return
        b=pix(base);r=pix(render) if render is not None else None;self.cache[key]=(b,r,dims,self.joblevel if r is not None else None)
        while len(self.cache)>6:del self.cache[next(iter(self.cache))]
        self.display(key,*self.cache[key]);
    def on_done(self,key,dest):
        if key in self.entries:self.entries[key].rendered.add(self.joblevel)
        for i in range(self.queue.count()):
            item=self.queue.item(i)
            if item.data(Qt.ItemDataRole.UserRole)==key:item.setText(Path(key).name+'  ✓');break
    def on_progress(self,i,n,name):self.progress.setRange(0,n);self.progress.setValue(i);self.status.setText(f'{self.mode.upper()}  {i}/{n}')
    def on_finish(self,errors):
        if errors:QMessageBox.warning(self,APP,'Some files failed:\n'+'\n'.join(errors[:12]))
    def cleanup(self):
        self.thread=None;self.worker=None;self.progress.hide();self.cancel_btn.hide();self.status.setText('● READY');self.update_controls();key=self.pending;self.pending=None
        if key and key==self.current():self.select()
    def cancel(self):
        if self.worker:self.worker.cancel=True;self.status.setText('Cancelling after current file…')
    def update_controls(self):
        busy=self.thread is not None;has=bool(self.entries)
        for b in (self.add,self.import_btn,self.settings_btn,self.dial):b.setEnabled(not busy)
        for b in (self.remove,self.render_btn,self.export_btn):b.setEnabled(has and not busy)
    def configure(self):
        d=QDialog(self);d.setWindowTitle('Settings');f=QFormLayout(d);q=QSpinBox();q.setRange(70,100);q.setValue(self.quality);f.addRow('JPEG quality',q);b=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);b.accepted.connect(d.accept);b.rejected.connect(d.reject);f.addRow(b)
        if d.exec():self.quality=q.value();self.settings.setValue('quality',self.quality)
    def closeEvent(self,e):
        if self.thread:self.cancel();QMessageBox.information(self,APP,'Processing is still active. Close again when it finishes.');e.ignore()
        else:e.accept()

def main():
    cv2.setNumThreads(2);app=QApplication(sys.argv);app.setStyle('Fusion');app.setStyleSheet(STYLE);win=Window();win.show()
    if '--smoke-test' in sys.argv:
        from PySide6.QtCore import QTimer
        # Exercise engine and export in the frozen process as well as showing the GUI.
        import numpy as np
        sample=np.full((48,64,3),12000,dtype=np.uint16)
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)/'smoke.jpg';save_jpeg(render_array(sample,'I',PROFILE),dest)
            with Image.open(dest) as im:assert im.size==(64,48)
        import rawpy
        QTimer.singleShot(350,app.quit)
    return app.exec()

if __name__=='__main__':
    try:sys.exit(main())
    except Exception:
        DATA.mkdir(parents=True,exist_ok=True);(DATA/'crash.log').write_text(traceback.format_exc(),encoding='utf-8');raise
