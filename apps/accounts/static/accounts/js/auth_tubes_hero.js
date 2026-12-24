(function(){
  var canvas = document.getElementById('tubes-canvas');
  var ctx = canvas.getContext('2d');
  var tubes = [];
  var N = 35;
  var raf;
  var mouse = {x:-9999,y:-9999};

  function rgb(h){
    return 'hsla('+h+',80%,62%,';
  }
  function makeTube(w,h){
    var angle = Math.random()*Math.PI*2;
    var speed = 0.3+Math.random()*1.0;
    var hue = Math.random()>0.5 ? 217+(Math.random()-0.5)*25 : 48+(Math.random()-0.5)*18;
    return {
      x:Math.random()*w, y:Math.random()*h,
      vx:Math.cos(angle)*speed, vy:Math.sin(angle)*speed,
      r:2+Math.random()*3, len:70+Math.random()*150,
      angle:angle, speed:speed, hue:hue,
      opacity:0.07+Math.random()*0.13
    };
  }
  function resize(){
    canvas.width  = window.innerWidth;
    canvas.height = window.innerHeight;
    tubes = [];
    for(var i=0;i<N;i++) tubes.push(makeTube(canvas.width,canvas.height));
  }
  function draw(){
    var w=canvas.width, h=canvas.height;
    ctx.clearRect(0,0,w,h);
    for(var i=0;i<tubes.length;i++){
      var t=tubes[i];
      var dx=t.x-mouse.x, dy=t.y-mouse.y;
      var dist=Math.sqrt(dx*dx+dy*dy);
      if(dist<180&&dist>0){
        var f=(180-dist)/180;
        t.vx+=(dx/dist)*f*0.25;
        t.vy+=(dy/dist)*f*0.25;
      }
      t.vx*=0.99; t.vy*=0.99;
      var cs=Math.sqrt(t.vx*t.vx+t.vy*t.vy);
      if(cs<t.speed*0.5){t.vx=(t.vx/(cs||1))*t.speed*0.5;t.vy=(t.vy/(cs||1))*t.speed*0.5;}
      t.x+=t.vx; t.y+=t.vy;
      t.angle=Math.atan2(t.vy,t.vx);
      if(t.x<-t.len)t.x=w+t.len;
      if(t.x>w+t.len)t.x=-t.len;
      if(t.y<-t.len)t.y=h+t.len;
      if(t.y>h+t.len)t.y=-t.len;
      var ex=t.x+Math.cos(t.angle)*t.len;
      var ey=t.y+Math.sin(t.angle)*t.len;
      var g=ctx.createLinearGradient(t.x,t.y,ex,ey);
      g.addColorStop(0,  rgb(t.hue)+'0)');
      g.addColorStop(0.3,rgb(t.hue)+t.opacity+')');
      g.addColorStop(0.7,rgb(t.hue)+t.opacity+')');
      g.addColorStop(1,  rgb(t.hue)+'0)');
      ctx.beginPath();ctx.moveTo(t.x,t.y);ctx.lineTo(ex,ey);
      ctx.strokeStyle=g;ctx.lineWidth=t.r;ctx.lineCap='round';ctx.stroke();
      ctx.beginPath();ctx.moveTo(t.x,t.y);ctx.lineTo(ex,ey);
      ctx.strokeStyle=rgb(t.hue)+(t.opacity*0.28)+')';
      ctx.lineWidth=t.r*2.5;ctx.stroke();
    }
    raf=requestAnimationFrame(draw);
  }
  window.addEventListener('resize',resize);
  window.addEventListener('mousemove',function(e){mouse.x=e.clientX;mouse.y=e.clientY;});
  resize();
  draw();
})();
