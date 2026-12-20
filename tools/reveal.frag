#version 330
// The Y axis increases from the top of both the GIS rasters and the readback buffer.
in vec2 s;
out vec4 frag;
uniform float t;
uniform float zoom;
uniform vec2 center;
uniform vec2 cs;
uniform vec4 inset;
uniform vec2 origin;
uniform sampler2D dayMap, nightMap, closeMap, landMap, flowMap, roofMap;
const vec2 dims=vec2(4320,2880);
const vec3 gold=vec3(1.,.615,.25);
const vec3 ice=vec3(.49,.815,1.);
float S(float a,float b,float x){return smoothstep(a,b,x);}
float band(float a,float b,float c,float d){return S(a,b,t)*(1.-S(c,d,t));}
float flare(float x,float w){float d=x/w; return 1./(1.+d*d);}
float noise(vec2 xy){
    vec3 p=fract(vec3(xy.xyx)*vec3(.1031,.103,.0973));
    p+=dot(p,p.yzx+33.33);
    return fract((p.x+p.y)*p.z);
}
vec3 addLight(vec3 surface,vec3 light){
    return surface+(1.-surface)*(1.-exp(-light));
}
void main(){
    vec2 delta=(s-.5)*vec2(4320,2430)/zoom;
    vec2 p=center+mat2(cs.x,cs.y,-cs.y,cs.x)*delta;
    vec2 uv=p/dims;
    vec2 nearUV=(uv-inset.xy)/inset.zw;
    vec2 radial=(p-origin)/2250.;
    float r=length(radial);
    float edge=length((s-.5)*vec2(1.15,1.));
    float grain=noise(s*vec2(1920.,1080.))-.5;
    vec3 night=texture(nightMap,uv).rgb;
    vec3 closer=texture(closeMap,nearUV).rgb;
    float border=min(min(nearUV.x,nearUV.y),min(1.-nearUV.x,1.-nearUV.y));
    float nearMix=band(10.14,12.46,14.1,15.97)*S(.0,.1,border);
    night=mix(night,closer,nearMix);
    vec3 day=texture(dayMap,uv).rgb;
    vec4 topo=texture(landMap,uv);
    vec3 road=texture(flowMap,uv).rgb;
    vec4 roof=texture(roofMap,uv);
    vec3 halo=textureLod(nightMap,uv,4.).rgb;
    vec3 daySoft=textureLod(dayMap,uv,3.).rgb;
    float luma=dot(day,vec3(.27,.62,.11));
    float water=topo.b;
    vec3 daylight=day*vec3(1.1,1.07,1.075)+vec3(-.018,.007,.03);
    daylight=mix(daylight,daylight*vec3(.7,1.12,1.25)+vec3(.0,.037,.09),water*.77);
    daylight+=.48*(day-daySoft);
    daylight=pow(max(daylight,vec3(.0)),vec3(.90));
    // A golden, soft-edged terminator passes over the river to reveal the source mosaic.
    float dawn=s.x*.85+s.y*.15+.13*(s.y-.5)*(s.y-.5)-(-.38+1.76*S(1.28,3.28,t));
    float morning=1.-S(-.24,.24,dawn);
    vec3 color=mix(night,daylight,morning);
    float dawnGate=band(1.48,1.95,2.73,3.19);
    color=addLight(color,gold*dawnGate*(.67*flare(dawn,.031)+.26*flare(dawn,.164))*(.42+luma));
    // Extract the original hillshade, contours and river mask.
    vec3 relief=vec3(.018,.041,.074)+vec3(.175,.237,.3)*pow(luma,.86);
    relief+=vec3(.10,.165,.22)*(topo.r-.48)+vec3(.06,.14,.17)*topo.g;
    relief=mix(relief,vec3(.012,.105,.17)+luma*vec3(.04,.26,.29),water);
    float survey=s.y*.58+s.x*.42-(1.42*S(3.73,5.97,t)-.21);
    float chart=1.-S(-.12,.12,survey);
    vec3 bank=vec3(.24,.87,1.)*(topo.a*.56 + textureLod(landMap,uv,3.).a*.26);
    float riverPower=band(3.92,5.03,6.52,8.3);
    relief+=bank*riverPower*(.79+1.3*flare(radial.x+.63-(t-4.5)*.75,.17));
    color=mix(color,relief,chart);
    color=addLight(color,ice*(flare(survey,.0018)*.39+.077*flare(survey,.045))*band(3.94,4.4,5.25,5.78));
    // Travelling route illumination. Channel G stores arrival time premultiplied by R.
    float arrival=road.g/max(.002,road.r);
    float passed=t-5.63-3.04*arrival;
    float main=road.r*S(-.14,.04,passed);
    float core=main*(.89+3.2*flare(passed-.03,.105));
    float late=t-6.24-r*1.76;
    float roadsOn=S(-.07,.55,late+.62);
    float after=band(5.45,6.0,8.25,10.9);
    vec3 filaments=gold*(core*2.03+road.b*1.68*roadsOn);
    filaments+=vec3(.89,.72,.52)*road.r*4.6*flare(passed,.043);
    // Source footprints carry per-roof material and activation seeds, plus edge coverage.
    float roofStart=late-.44*roof.b;
    float tracing=roof.r*.12+roof.a*.53;
    float traceGate=S(-.36,.07,roofStart)*band(6.15,6.65,8.42,10.22);
    vec3 buildings=ice*tracing*traceGate*(.65+.76*roof.g+2.31*flare(roofStart-.06,.19));
    color=addLight(color,buildings+filaments*after);
    // Lamps appear in coherent blocks, not as uniformly scattered points.
    float phase=1.3*radial.x-.47*radial.y+2.9*r;
    float timing=.40*sin(11.*radial.x+3.*radial.y)+.25*cos(14.*radial.y);
    float on=t-8.16-.63*phase-.65*timing-.79*roof.b;
    float pulse=flare(on-.19,.23);
    float fade=S(-.44,.43,on);
    float lit=mix(fade,1.,S(10.38,11.56,t));
    float blaze=band(7.59,8.38,10.36,11.72);
    float value=max(max(night.r,night.g),night.b);
    vec3 fire=night+blaze*(.63*halo+.19*night)*pulse;
    fire+=blaze*gold*flare(on-.13,.09)*(.03+road.r*.61+value*roof.g*.74);
    fire=addLight(fire,filaments*.16*after);
    color=mix(color,fire,lit);
    // Small-scale atmospheric glints follow existing highlights, with a periodic 18 s clock.
    float nightWindow=1.-morning*(1.-S(8.8,11.65,t));
    float twinkle=sin(6.283185*(2.*t/18.)+39.*p.x/532.+31.*p.y/281.);
    float shimmer=sin(6.283185*(5.*t/18.)+p.y*.61+p.x*.23);
    color+=nightWindow*(.018*twinkle+.024*shimmer)*night*S(.29,.86,value);
    color+=nightWindow*(.007+.005*shimmer)*water*vec3(.15,.53,.89);
    color+=nightWindow*vec3(.070,.052,.046)*max(halo-.16,vec3(0.));
    color*=1.10-.68*edge*edge;
    color=mix(vec3(.005,.013,.03),color,1.-.57*(1.-S(.0,.49,s.y))*(1.-S(.03,.48,s.x))*.78);
    float title=1.-S(1.26,2.06,t)+S(16.26,17.44,t);
    float panel=max(title,band(2.14,2.72,11.08,11.87));
    color=mix(color,vec3(.008,.017,.035),panel*.85*(1.-S(.03,.55,s.x))*S(.51,.96,s.y));
    color*=1.-.46*S(.73,1.,s.y)*panel;
    color*=1.-.32*(1.-S(.05,.23,s.y))*S(.64,.91,s.x);
    color+=grain*.009;
    frag=vec4(clamp(color,0.,1.),1.);
}
