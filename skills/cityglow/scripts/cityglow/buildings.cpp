// CityGlow: subpixel roof scan conversion and depth-tested wall fragments.
// Units for facade bands, courtyards, parapets and roof hardware are metres.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
using std::max;
using std::min;
using std::abs;
namespace {
struct Color {
    float r,g,b;
    Color operator*(float f) const {return {r*f,g*f,b*f};}
    Color operator+(Color o)const {return {r+o.r,g+o.g,b+o.b};}
};
struct Pixel { Color rgb; float depth; };
struct Point { float x,y; };
struct Block { float x0,y0,x1,y1,cx,cy,ex,ey,length,width,height,kind,activity,material,seed,first,last; };
struct Ring { int start,end; };
using Id=uint32_t;
inline float rnd(Id seed,int x,int y=0){
    Id v=seed+Id(x)*0x9E3779B9U+Id(y)*0x85EBCA77U;
    v^=v>>16;v*=0x7feb352dU;v^=v>>15;v*=0x846ca68bU;v^=v>>16;
    return float(v>>8)*(1.f/16777216.f);
}
inline float clip(float a){return std::clamp(a,0.f,1.f);}
inline float fract(float a){return a-std::floor(a);}
inline float sq(float a){return a*a;}
inline Color mix(Color a,Color b,float l){return a*(1-l)+b*l;}
const Color gold{1.f,.50f,.16f}, ice{.48f,.72f,1.f}, white{.92f,.95f,1.f};
struct Material {
    Id seed;
    bool factory, shop, tall, big, civic, outline;
    float intensity,gain,skin,occupancy,width,pitch;
    Color alloy,windows,sign;
    Material(const Block& a) {
        seed=Id(a.seed);
        factory=a.kind==4; shop=a.kind==5;
        civic=a.kind==6; tall=a.height>46; big=a.width>32;
        float k=rnd(seed,92);
        intensity=.48f+1.5f*rnd(seed,7);
        gain=a.activity*(.18f+1.8f*sq(k));
        skin=.003f+.015f*a.material*intensity;
        occupancy=.09f+.5f*sq(rnd(seed,4))+(shop?.14f:.01f);
        windows=mix(white,gold,clip(rnd(seed,2)*1.74f-.58f));
        if(factory||rnd(seed,14)<.17f) windows=mix(ice,white,rnd(seed,3));
        if(rnd(seed,27)<.075f)windows=Color{.16f,.44f,1.f};
        alloy=mix(Color{.34f,.55f,.94f}, Color{.96f,.86f,.78f},rnd(seed,15));
        if(factory&&rnd(seed,119)<.4f)alloy=Color{.14f,.35f,.92f};
        float hue=rnd(seed,16);
        sign=hue<.04f?Color{1.f,.044f,.014f}:hue<.24f?Color{.055f,.34f,1.f}:
             hue<.55f?Color{1.f,.52f,.12f}:mix(ice,white,rnd(seed,40));
        outline=rnd(seed,5)<(shop?.54f:civic?.25f:tall?.19f:.028f);
        width=std::max(3.f,a.width);
        pitch=3.f+.78f*rnd(seed,38);
    }
    // Pitched concrete, parapet slabs, repeating vents, rooflights and plant housings.
    inline Color roof(float u,float v) const {
        float val=skin;
        float r=fract((u+14.23f)/11.f), t=fract((v-2.17f)/8.f);
        int panel=int(std::floor(u/13.f)),row=int(std::floor(v/9.f));
        float tiles=rnd(seed+12,panel,row);
        if(!big&&!shop&&!tall&&!factory) {
            val*=v<0?.62f:1.24f;
            if(abs(v)<.48f)val*=1.64f;
            if(r<.13f&&abs(v)<2.8f)val*=.44f;
            if(t>.78f&&r>.52f&&r<.89f)val*=1.32f;
        } else {
            float ridge=fract(v/13.f+.36f);
            val*=.62f+.65f*ridge;
            if(ridge<.08f||r<.038f)val*=.38f;
            if(ridge>.87f&&r>.13f) val*=factory?3.6f:1.68f;
            if(tiles>.58f&&t>.21f&&t<.81f&&r>.3f&&r<.80f){
                val*=t<.32f||r<.4f?.24f:1.78f;
            }
        }
        val*=(.73f+.6f*tiles);
        Color col=alloy*val;
        if((big||tall) && abs(v)<width*.33f){
            if(t>.72f&&r<.68f&&tiles>.73f)
                col=col+ice*(gain*(shop?.31f:.067f));
            if(factory&&fract((v+1.5f)/16.f)<.114f&&r>.1f&&tiles>.28f)
                col=col+windows*(gain*.13f);
        }
        if(tall&&abs(u)<4.f&&abs(v)<3.f)col=col*(u<-2.f?.31f:2.2f);
        return col;
    }
    // Window grid in wall coordinates. Floor-wide patterns and shared bays.
    inline Color wall(float u,float z,float height,float facing,Id face)const{
        float f=z/pitch,b=u/(factory?5.6f:3.2f);
        int bay=int(b),floor=int(f);
        float level=rnd(seed+149, floor);
        float unit=rnd(face+25,bay/3,floor);
        float glint=rnd(face,bay,floor);
        float fy=fract(f),fx=fract(b);
        float glazing=(fy>.24f&&fy<.89f&&fx>.12f&&fx<.87f)?1.f:.025f;
        float value=.10f+.9f*facing;
        Color body=alloy*(skin*.34f*value*(.46f+.73f*glint));
        if(!factory && glint*.4f+unit*.46f+.14f*level> .86f-.65f*occupancy) {
            float e=(.05f+.83f*sq(unit)+1.5f*sq(glint))*gain;
            Color lamp=mix(windows,glint>.8f?white:gold,.40f*rnd(face+1,bay/2,floor));
            body=body+lamp*(e*glazing*value);
        }
        if((shop||tall)&&fy<.135f&&level>.72f)
            body=body+sign*(.16f*value*gain);
        if(z<4.6f && ((shop&&unit>.09f)||unit>.7f))
            body=body+windows*((.15f+2.3f*glint)*glazing*gain);
        if((outline||shop)&&height-z<1.1f)
            body=body+sign*(gain*(.24f+2.1f*glint));
        return body;
    }
};
struct Tile {
    int x0,y0,w,h,ss;
    float px,dx,dy,amt;
    std::vector<Pixel> z;
    std::vector<float> cuts;
    const Point *points;
    const Ring *rings;
    Tile(int i,int j,int width,int height,int ss,float m,float tilt,
         const Point *p,const Ring *r):x0(i),y0(j),w(width*ss),h(height*ss),ss(ss),
        px(m/ss),dx(-.32f*tilt),dy(-.9474175f*tilt),amt(tilt),z(w*h),points(p),rings(r){}
    inline float X(float x)const {return (x-x0+.5f)*ss-.5f;}
    inline float Y(float y)const {return (y-y0+.5f)*ss-.5f;}
    void object(const Block &a) {
        Material mat(a);
        float H=a.height,rx=dx*H/px,ry=dy*H/px;
        float cx=X(a.cx)+rx,cy=Y(a.cy)+ry;
        int yb=max(0,int(std::ceil(Y(a.y0)+ry))),ye=min(h,int(std::ceil(Y(a.y1)+ry)));
        // Even-odd fill across all rings preserves courtyards.
        for(int y=yb;y<ye;++y){
            cuts.clear();
            for(int k=int(a.first);k<int(a.last);++k){
                for(int n=rings[k].start; n<rings[k].end-1; ++n) {
                    auto p=points[n],q=points[n+1];
                    float ay=Y(p.y)+ry,by=Y(q.y)+ry;
                    if((ay>y)==(by>y))continue;
                    cuts.push_back(X(p.x)+rx+(y-ay)*(q.x-p.x)*ss/(by-ay));
                }
            }
            std::sort(cuts.begin(),cuts.end());
            for(size_t n=0;n+1<cuts.size();n+=2){
                int left=max(0,int(std::ceil(cuts[n]))),right=min(w,int(std::ceil(cuts[n+1])));
                for(int x=left;x<right;++x) {
                    Pixel& p=z[y*w+x];
                    if(p.depth>=H)continue;
                    float u=(x-cx)*px,v=(y-cy)*px;
                    p={mat.roof(u*a.ex+v*a.ey,v*a.ex-u*a.ey),H};
                }
            }
        }
        // Render visible walls by inverting their projected parallelograms.
        for(int k=int(a.first);k<int(a.last);++k){
            for(int n=rings[k].start;n<rings[k].end-1;++n) {
                Point A=points[n],B=points[n+1];
                float ax=X(A.x),ay=Y(A.y),bx=X(B.x),by=Y(B.y);
                float vx=bx-ax,vy=by-ay, len=std::sqrt(vx*vx+vy*vy);
                if(len<.005f) continue;
                float ex=vx/len,ey=vy/len,den=ey*dx-ex*dy;
                float facing=clip(.62f*ex+.53f*ey+.36f);
                Id face=mat.seed+Id(n-rings[k].start)*1727U;
                float radius=std::max(.8f,1.55f/px);
                int xa=max(0,int(std::floor(min(ax,bx)+rx-radius)));
                int xe=min(w,int(std::ceil(max(ax,bx)+radius)));
                int ya=max(0,int(std::floor(min(ay,by)+ry-radius)));
                int ys=min(h,int(std::ceil(max(ay,by)+radius)));
                float lum=mat.gain*(.12f+.88f*rnd(face,426))*mat.intensity;
                float rim=min(.85f,max(.22f,.65f/px));
                float length=len*px;
                for(int y=ya;y<ys;++y) for(int x=xa;x<xe;++x) {
                    Pixel &q=z[y*w+x];
                    if(q.depth>H+.01f)continue;
                    float s=(x-ax)*ex+(y-ay)*ey;
                    float d=(y-ay)*ex-(x-ax)*ey;
                    if(den>.0001f && d<0) {
                        float elev=-d*px/den;
                        if(elev<=H&&elev>q.depth) {
                            float u=s*px-(dx*ex+dy*ey)*elev;
                            if(u>=0&&u<=length)
                                q={mat.wall(u,elev,H,facing,face),elev};
                        }
                    }
                    // Isolate the material rim from functional lighting and the lamp row.
                    float across=d+H*den/px;
                    if(abs(across)>radius)continue;
                    float u=(s-(rx*ex+ry*ey))*px;
                    if(u<-.06f||u>length+.06f) continue;
                    float r=rnd(face+42,int(u/3.75f));
                    float group=rnd(face+19,int(u/11.f));
                    if(q.depth==H&&across<0&&across>-rim){
                        q.rgb=q.rgb*(.38f+1.6f*clip(.5f-.45f*ex+.35f*ey));
                        if(abs(across)<.45f)q.rgb=q.rgb+ice*(.014f*mat.intensity);
                    }
                    float bright=mat.outline? .22f+1.95f*group :
                               (mat.shop||mat.big||mat.tall)?.006f+.19f*sq(group):.004f;
                    float glow=lum*bright;
                    float occ=.35f*group+.65f*r;
                    if(occ>.73f&&(fract(u/3.75f)>.19f || px>1.65f))
                        glow+=lum*(.23f+sq(r)*2.7f)*(.24f+.76f*facing);
                    if(amt<.045f)glow*=1.42f;
                    float coverage=clip(.53f+min(1.3f,(mat.outline?.65f:.49f)/px)-abs(across));
                    if(coverage>0){
                        Color edge=mat.outline?mat.sign:mat.windows;
                        if((mat.shop||mat.tall)&&length>10&&u<1.6f&&rnd(face,56)>.49f)
                            glow+=mat.gain*3.f;
                        q.rgb=q.rgb+edge*(glow*coverage);
                    }
                }
            }
        }
    }
};
}
#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif
EXPORT void architecture(float *out,int w,int h,float mpp,float tilt,int ss,
                         const Point* points,const Ring* rings,const Block* data,int count) {
    constexpr int N=192;
    int width=(w+N-1)/N,height=(h+N-1)/N;
    std::vector<std::vector<int>> bins(width*height);
    for(int i=0;i<count;++i) {
        auto &a=data[i];
        float ext=(tilt*a.height+2)/mpp+2;
        for(int j=max(0,int((a.y0-ext)/N));j<=min(height-1,int((a.y1+ext)/N));++j)
            for(int k=max(0,int((a.x0-ext)/N));k<=min(width-1,int((a.x1+ext)/N));++k)
                bins[j*width+k].push_back(i);
    }
    #pragma omp parallel for schedule(dynamic,1) num_threads(4)
    for(int bin=0;bin<width*height;++bin) {
        if(bins[bin].empty())continue;
        int x=(bin%width)*N,y=(bin/width)*N;
        int W=min(N,w-x),H=min(N,h-y);
        Tile t(x,y,W,H,ss,mpp,tilt,points,rings);
        for(int i:bins[bin])t.object(data[i]);
        float weight=1.f/(ss*ss);
        for(int j=0;j<H;++j) for(int i=0;i<W;++i){
            Color col{}; int solid=0;
            for(int v=0;v<ss;++v) for(int u=0;u<ss;++u){
                auto &p=t.z[((j*ss+v)*t.w+i*ss+u)];
                col=col+p.rgb;
                solid+=(p.depth>0);
            }
            float *target=&out[((j+y)*w+x+i)*4];
            target[0]=col.r*weight;target[1]=col.g*weight;
            target[2]=col.b*weight;target[3]=solid*weight;
        }
    }
}
