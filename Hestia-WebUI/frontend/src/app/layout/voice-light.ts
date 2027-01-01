/**
 * The light of the conversation by voice (docs/work/2027-01-01-usable-chat): soft veils that move with who is speaking,
 * and the assistant standing in them, alive (breathing, blinking, lips on the voice) from ONE drawing bent in the shader.
 * Without her there is a heart of light in her place. WebGL2; `null` from `open` = the browser has none.
 */
export type Mood = 'listen' | 'think' | 'speak';

const COLORS: Record<Mood, number[][]> = {
  listen: [[.06, .62, .56], [.12, .34, .86], [.25, .82, .72]], think: [[.10, .25, .70], [.20, .20, .62], [.08, .50, .62]], speak: [[.42, .22, .82], [.10, .45, .85], [.95, .36, .62]],
};
/** The drawing in its own px (the files hold it at twice this size): how much of her is seen, from the head down. */
const SEEN = 900;

const FRAGMENT = `#version 300 es
precision highp float;out vec4 o;
uniform vec2 R;uniform float P,T,L,her,S,sc;uniform vec2 C;uniform vec4 mv;uniform vec4 fc;uniform float tail;
uniform vec3 c0,c1,c2;uniform sampler2D fig,fac;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fb(vec2 p){float s=0.,a=.55;for(int i=0;i<3;i++){s+=a*n(p);p=mat2(.8,.6,-.6,.8)*p*1.95+7.3;a*=.45;}return s;}
float sm(float v){v=clamp(v,0.,1.);return v*v*(3.-2.*v);}
vec4 figure(vec2 q,float lod){vec2 u0=q/vec2(512.,1024.); // q = px of the drawing
  q.x-=mv.x*sm((1196.-q.y)/950.);q.y+=mv.y*sm((640.-q.y)/330.);
  float ab=sm((248.-q.y)/48.);vec2 d=q-vec2(375.,226.);float c=cos(mv.z),s=sin(mv.z);
  q=mix(q,vec2(375.,226.)+vec2(d.x*c+d.y*s,-d.x*s+d.y*c)-vec2(0.,mv.w),ab);
  q.x-=tail*sm((q.x-436.)/30.)*sm((q.y-95.)/130.)*sm((268.-q.y)/14.);
  vec2 u=(q-vec2(160.,0.))/vec2(512.,1024.);
  vec2 e=smoothstep(vec2(0.),vec2(.01),u)*smoothstep(vec2(0.),vec2(.01),1.-u);if(e.x*e.y<=0.)return vec4(0.);
  vec4 t=(lod<1.?textureGrad(fig,u,dFdx(u0),dFdy(u0)):textureLod(fig,u,lod+1.))*e.x*e.y;
  vec2 f=(q-vec2(250.,30.))/280.;vec2 g=(f-vec2(.4775,.5175))/vec2(.1775,.1875);
  float m=1.-smoothstep(.72,1.1,length(g));
  if(m>0.&&lod<1.){vec3 a=t.rgb;vec2 v=vec2(f.x/4.,f.y);
   a=mix(a,texture(fac,v+vec2(.5,0.)).rgb,fc.z);a=mix(a,texture(fac,v+vec2(.75,0.)).rgb,fc.w);
   a=mix(a,texture(fac,v).rgb,fc.x);a=mix(a,texture(fac,v+vec2(.25,0.)).rgb,fc.y);t.rgb=mix(t.rgb,a,m*t.a);}
  return t;}
void main(){
  vec2 px=vec2(gl_FragCoord.x,R.y-gl_FragCoord.y);float mn=min(R.x,R.y);
  vec2 p=(px-vec2(.5*R.x,.42*R.y))/R.y;p.x*=mix(1.,1.5,step(R.x,R.y*.8));  // y down
  float up=1.-px.y/R.y;
  // soft veils: three noises, each bending the next
  float a=fb(p*1.15+vec2(P*.10,P*.16));
  float b=fb(p*vec2(1.5,1.05)+vec2(a*1.9-P*.07,a*1.1+P*.20));
  float d=fb(p*vec2(2.3,.75)+vec2(b*2.3+P*.05,-a*1.2+P*.12));
  float veil=smoothstep(.25,.85,b)*.75+pow(smoothstep(.2,.95,1.-abs(d*2.1-1.05)),2.2)*.75;
  vec3 col=mix(c0,c1,smoothstep(.30,.70,a));col=mix(col,c2,smoothstep(.42,.78,d)*.8);
  float floorL=exp(-max(up-.02-.10*L-.12*(a-.5),0.)*(4.1-1.5*L));
  vec2 hp=p-vec2(0.,-.06);float hal=exp(-dot(hp*vec2(1.25,1.15),hp*vec2(1.25,1.15))*(7.5-3.*L));
  float arms=exp(-pow(abs(p.x)*1.05+(p.y)*.55-.34+.25*(a-.5),2.)*16.)*smoothstep(-.62,.15,p.y);
  float mask=floorL*.95+hal*(.50+.45*L)+arms*(.28+.35*L);
  vec3 bg=mix(vec3(.012,.030,.045),vec3(.018,.050,.070),smoothstep(0.,1.,up*.4+.3*a));
  vec3 li=col*mask*(.20+veil*(.85+.5*L));
  li+=mix(col,vec3(1.),.35)*pow(veil*mask,3.)*.30;                       // the folds catch the light
  // a heart of light where she would be
  vec2 op=(px-vec2(.5*R.x,.37*R.y))/min(R.y,R.x*1.55);float rr=length(op),an=atan(op.y,op.x);vec3 heart=vec3(0.);
  for(int i=0;i<5;i++){float k=float(i);float w=sin(an*2.+P*(.5+.11*k)+k*1.3)*.5+sin(an*3.-P*(.62-.07*k)+k*2.1)*.35;
   float r=.155+.045*L+w*(.010+.050*L)+k*.0035;float wd=.006+.012*(.5+.5*sin(an+P*.4+k*1.9))+.006*k*L;
   heart+=mix(mix(c0,c1,.5+.5*sin(k*1.7+an)),c2,.5+.5*sin(an+k+P*.3))*(exp(-pow((rr-r)/wd,2.))*.55+exp(-pow((rr-r)/(wd*5.),2.))*.13);}
  heart+=mix(col,vec3(1.),.75)*exp(-rr*rr*(900.-500.*L))*1.6+col*exp(-rr*rr*30.)*(.35+.5*L);
  li+=heart*(1.-her)*(1.+.6*L);
  vec3 x=bg+li;
  // dust in the light
  for(int i=0;i<2;i++){float k=5.+float(i)*4.;vec2 g=(px-vec2(.5*R.x,0.))/min(R.y,R.x*1.6)*k*.8+vec2(sin(P*.2+float(i))*.4,P*(.28+.12*float(i)));vec2 id=floor(g);vec2 w=vec2(h(id),h(id+9.1));
   float tw=.5+.5*sin(T*(.6+w.x)+w.y*40.);float r=.018+.075*w.y*w.y;float s=step(.80,h(id+3.7));
   x+=mix(col,vec3(1.),.5)*s*tw*exp(-pow(length(fract(g)-.25-.5*w)/r,2.))*.38*clamp(mask*1.4,0.,1.);}
  x*=1.-.35*smoothstep(.45,1.1,length((px/R-.5)*vec2(1.,.8))*1.5);
  float bl=0.,fade=0.;vec2 q=(px-C)/sc+vec2(372.,0.);
  if(her>.001){fade=1.-smoothstep(.52,.76,px.y/R.y+.05*(b-.5));bl=figure(q,5.5).a;x+=mix(col,vec3(1.),.15)*bl*.55*(.7+.8*L)*fade*her;}
  x=1.-exp(-x*1.25);x=pow(x,vec3(.94));
  if(her>.001){
   float b2=figure(q,4.).a;
   vec4 f=figure(q,0.);
   float rim=clamp(1.-b2*1.05,0.,1.);
   vec3 lum=mix(vec3(1.),.75+col*.5,.35);vec3 body=f.rgb*lum*(.96+.06*L)+f.a*(col*rim*(.55+.7*L)+col*.03);
   body+=f.a*col*veil*floorL*.25;
   float al=f.a*fade*her;
   x=x*(1.-al)+body*fade*her;
  }
  x+=(h(gl_FragCoord.xy)-.5)/255.;o=vec4(x,1.);}`;

const ease = (a: number, b: number, d: number, k: number) => a + (b - a) * (1 - Math.exp(-d * k));

export class VoiceLight {
  private at: Record<string, WebGLUniformLocation | null> = {};
  private phase = 0; private loud = 0; private last = 0; private here = 0; private head = 0; private nod = 0; private lips = 0; private up = 0;
  private col = COLORS.listen.map(c => [...c]);
  private figure = false;

  static open(canvas: HTMLCanvasElement): VoiceLight | null {
    const g = canvas.getContext('webgl2', { alpha: false, antialias: false, powerPreference: 'high-performance' });
    if (!g) return null;
    const program = g.createProgram()!;
    for (const [type, text] of [[g.VERTEX_SHADER, '#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}'], [g.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const s = g.createShader(type)!;
      g.shaderSource(s, text);
      g.compileShader(s);
      if (!g.getShaderParameter(s, g.COMPILE_STATUS)) { console.warn(g.getShaderInfoLog(s)); return null; }
      g.attachShader(program, s);
    }
    g.linkProgram(program);
    if (!g.getProgramParameter(program, g.LINK_STATUS)) return null;
    g.useProgram(program);
    return new VoiceLight(canvas, g, program);
  }

  private constructor(private canvas: HTMLCanvasElement, private g: WebGL2RenderingContext, private program: WebGLProgram) {
    for (let unit = 0; unit < 2; unit++) {              // something to read until the pictures are here
      g.activeTexture(g.TEXTURE0 + unit);
      g.bindTexture(g.TEXTURE_2D, g.createTexture());
      g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, 1, 1, 0, g.RGBA, g.UNSIGNED_BYTE, new Uint8Array(4));
    }
    g.uniform1i(this.u('fig'), 0);
    g.uniform1i(this.u('fac'), 1);
  }

  /** Her drawing and the four faces (two for speaking, eyes closed, eyes up). */
  async load(figure: string, faces: string): Promise<void> {
    try {
      const [a, b] = await Promise.all([figure, faces].map(async url => { const i = new Image(); i.src = url; await i.decode(); return i; }));
      [a, b].forEach((i, unit) => {
        const g = this.g;
        g.activeTexture(g.TEXTURE0 + unit);
        g.bindTexture(g.TEXTURE_2D, g.createTexture());
        g.pixelStorei(g.UNPACK_PREMULTIPLY_ALPHA_WEBGL, unit === 0);
        g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, i);
        g.generateMipmap(g.TEXTURE_2D);
        g.texParameteri(g.TEXTURE_2D, g.TEXTURE_MIN_FILTER, g.LINEAR_MIPMAP_LINEAR);
        for (const k of [g.TEXTURE_WRAP_S, g.TEXTURE_WRAP_T]) g.texParameteri(g.TEXTURE_2D, k, g.CLAMP_TO_EDGE);
      });
      this.figure = true;
    } catch { this.figure = false; }
  }

  private u(name: string) { return this.at[name] ??= this.g.getUniformLocation(this.program, name); }

  /** One picture. `t` in seconds, `voice` 0…1, `her` = she is there; `still` = nothing moves by itself. */
  draw(t: number, mood: Mood, voice: number, her: boolean, still = false): void {
    const g = this.g, d = Math.min(.05, Math.max(.001, t - this.last)), T = still ? 0 : t;
    this.last = t;
    this.loud = ease(this.loud, mood === 'think' ? .22 + .1 * Math.sin(T * 1.8) : .18 + voice * .72, d, voice > this.loud ? 7 : 2.6);
    if (!still) this.phase += d * (.55 + this.loud * 1.1);
    this.col = this.col.map((c, i) => c.map((x, j) => ease(x, COLORS[mood][i][j], d, 1.3)));
    this.here = ease(this.here, her && this.figure ? 1 : 0, d, 3);
    this.lips = ease(this.lips, mood === 'speak' ? voice : 0, d, 22);
    this.up = ease(this.up, mood === 'think' ? 1 : 0, d, 5);
    const blink = T % 4.3, closed = !still && blink < .16 ? Math.sin(blink / .16 * Math.PI) : 0, other = .5 + .5 * Math.sin(t * 6.3), L = this.loud;
    this.head = ease(this.head, mood === 'listen' ? .085 + .02 * Math.sin(T * .9) : mood === 'think' ? -.075 + .02 * Math.sin(T * .7) : .035 * Math.sin(T * 1.3), d, 2.5);
    this.nod = ease(this.nod, mood === 'speak' ? 3 * L : mood === 'listen' ? 2 + 2 * Math.max(0, Math.sin(T * 1.6)) : -3, d, 5);

    const c = this.canvas, w = c.clientWidth, h = c.clientHeight, dp = Math.min(devicePixelRatio || 1, 2, Math.sqrt(2.6e6 / Math.max(1, w * h)));
    const W = Math.max(1, Math.round(w * dp)), H = Math.max(1, Math.round(h * dp));
    if (c.width !== W || c.height !== H) { c.width = W; c.height = H; g.viewport(0, 0, W, H); }
    const size = Math.min(H * .98 / SEEN, W * .98 / 400);
    g.uniform2f(this.u('R'), W, H);
    for (const [k, v] of Object.entries({ P: this.phase, T, L, her: this.here, sc: size, tail: 5 * Math.sin(T * .8 - .9) + this.head * 40 })) g.uniform1f(this.u(k), v);
    g.uniform2f(this.u('C'), W / 2, Math.max(H * .05, H * .29 - 165 * size));
    g.uniform4f(this.u('mv'), 4 * Math.sin(T * .8), 5 * (.5 - .5 * Math.cos(T * 1.5)), this.head, this.nod);
    g.uniform4f(this.u('fc'), Math.min(1, this.lips * 1.5) * (1 - other * .7), Math.min(1, this.lips * 1.2) * other * .7, closed, this.up);
    ['c0', 'c1', 'c2'].forEach((k, i) => g.uniform3f(this.u(k), this.col[i][0], this.col[i][1], this.col[i][2]));
    g.drawArrays(g.TRIANGLES, 0, 3);
  }

  close(): void { this.g.getExtension('WEBGL_lose_context')?.loseContext(); }
}
