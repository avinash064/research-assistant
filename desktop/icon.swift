import AppKit

let image = NSImage(size: NSSize(width:1024, height:1024))
image.lockFocus()
let rect = NSRect(x:80, y:80, width:864, height:864)
let tile = NSBezierPath(roundedRect:rect,xRadius:184,yRadius:184)
NSGradient(starting:NSColor(srgbRed:0.17,green:0.48,blue:0.98,alpha:1),
           ending:NSColor(srgbRed:0.04,green:0.15,blue:0.45,alpha:1))!.draw(in:tile,angle:-70)
NSColor.white.setStroke()
let book = NSBezierPath()
book.move(to:NSPoint(x:218,y:688))
book.line(to:NSPoint(x:218,y:320))
book.curve(to:NSPoint(x:512,y:245),controlPoint1:NSPoint(x:330,y:328),controlPoint2:NSPoint(x:453,y:296))
book.curve(to:NSPoint(x:806,y:320),controlPoint1:NSPoint(x:571,y:296),controlPoint2:NSPoint(x:694,y:328))
book.line(to:NSPoint(x:806,y:688))
book.lineWidth=42; book.lineCapStyle = .round; book.lineJoinStyle = .round; book.stroke()
let points = [NSPoint(x:350,y:500), NSPoint(x:512,y:682), NSPoint(x:674,y:500), NSPoint(x:512,y:395)]
let graph = NSBezierPath()
for (a,b) in [(0,1),(1,2),(0,3),(2,3),(1,3)] {
    graph.move(to:points[a]); graph.line(to:points[b])
}
graph.lineWidth=24; graph.stroke()
for (i,p) in points.enumerated() {
    (i == 1 ? NSColor(srgbRed:0.4,green:1,blue:0.88,alpha:1) : NSColor.white).setFill()
    NSBezierPath(ovalIn:NSRect(x:p.x-50,y:p.y-50,width:100,height:100)).fill()
}
image.unlockFocus()
let png = NSBitmapImageRep(data:image.tiffRepresentation!)!.representation(using:.png, properties:[:])!
try png.write(to:URL(fileURLWithPath:CommandLine.arguments[1]))
