// Small, deterministic landscape illustrations for battlefield sites.
// The game RNG is never consulted by display code.
const terrain = (() => {
  const cache = new Map();
  const themes = {
    "The Arena's Greatest": ["#401937","#d0604c","#ffe8ad","#83393b","#251428","arena"],
    "Reaver's Row": ["#142748","#478bad","#ffcbaf","#34506b","#0d2036","harbor"],
    "Grove of the God-Willow": ["#091a2c","#258883","#a4f7c4","#12424a","#071d2b","grove"],
    "Trifarian War Camp": ["#341a35","#cd5645","#ffcc86","#763443","#211323","camp"],
    "Targon's Peak": ["#1e1b48","#6556a8","#fed2fa","#3b336e","#17172e","peak"],
    "Bandle Tree": ["#162439","#6da259","#fbf6a0","#38614a","#0b2227","grove"],
    "Vilemaw's Lair": ["#140e29","#663779","#e091df","#392943","#130e24","cave"],
    "Obelisk of Power": ["#24113a","#496caa","#fff2cb","#46305b","#16172f","pillar"],
    "Aspirant's Climb": ["#312a45","#a15e80","#ffdbba","#4b375c","#19152f","peak"],
    "Void Gate": ["#210d29","#913d88","#ffa0e0","#49274a","#140c21","pillar"],
    "Monastery of Hirana": ["#2b1d40","#a96782","#fff2bb","#663652","#211931","temple"],
    "Sigil of the Storm": ["#17253e","#4579a8","#b8f1ff","#3c4873","#0c1531","storm"],
    "The Candlelit Sanctum": ["#2e1529","#af5937","#fff196","#6a3928","#1d111c","sanctum"],
    "The Dreaming Tree": ["#221238","#985ca8","#ffd6ef","#573256","#170f29","grove"],
    "Zaun Warrens": ["#052a2b","#479876","#c3f889","#17574a","#0a1b24","city"],
    "Windswept Hillock": ["#142f4c","#4f94b1","#fef2bc","#345875","#0d2032","hill"]
  };
  function landscape(name) {
    const [night,sky,sun,mid,ink,mode]=themes[name] || themes["Windswept Hillock"];
    let seed = name.length*215;
    const r=()=> (seed = (Math.imul(1664525,seed)+1013904223)>>>0)/4294967296;
    let art = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 520" preserveAspectRatio="none">
    <defs>
      <linearGradient id="sky" x2="0" y2="1">
        <stop stop-color="${night}"/><stop offset=".35" stop-color="${sky}"/><stop offset=".54" stop-color="${sun}"/>
        <stop offset=".75" stop-color="${mid}"/><stop offset="1" stop-color="${ink}"/>
      </linearGradient>
      <radialGradient id="mist"><stop stop-color="${sun}" stop-opacity=".8"/><stop offset="1" stop-color="${sky}" stop-opacity="0"/></radialGradient>
      <linearGradient id="v" x2="0" y2="1"><stop stop-color="${ink}"/><stop offset=".48" stop-color="${ink}" stop-opacity="0"/><stop offset=".98" stop-color="${ink}"/></linearGradient>
    </defs><path fill="url(#sky)" d="M0 0h800v520H0z"/>`;
    const path=(d,fill=ink,a=1)=>{art+=`<path fill="${fill}" opacity="${a}" d="${d}"/>`};
    const dot=(x,y,size,c=sun,a=1)=>{art+=`<circle cx="${x}" cy="${y}" r="${size}" fill="${c}" opacity="${a}"/>`};
    const fog=(x,y,w,h)=>{art+=`<ellipse cx="${x}" cy="${y}" rx="${w}" ry="${h}" fill="url(#mist)"/>`};
    const hill=(x,y,w,h,c,a=1)=>{
      let d='M'+x+' '+y;
      for(let j=1;j<=32;j++){
        const y1=y-h*(1-Math.abs(16-j)/16)+(r()-.5)*h/9;
        d+=` L${x+w*j/32} ${y1}`;
      }
      path(d+'v200h-'+w+'Z',c,a);
    };
    const forest=mode==='grove'||mode==='cave',left=mode==='camp'||mode==='peak';
    let cx=left?167:625;
    fog(cx,207,320,214);dot(cx,196,mode==='camp'?58:39,sun,.76);
    dot(cx,196,mode==='camp'?53:34,'#fffac9',.52);
    for(let i=0;i<150;i++)dot(800*r(),220*r(),.3+1.5*r(),sun,r()*.8);
    for(let i=0;i<58;i++){
      let x=900*r()-80,y=104+r()*180,w=r()*160+10;
      path(`M${x} ${y} q${w/2} ${-r()*19} ${w} -3 l${-w*0.8} 6z`,r()>.4?night:sun,r()*.14);
    }
    for(let i=0;i<10;i++){
      let h=60+r()*140,x=i*96-150;
      hill(x,319,220,h,mid,.32);
      if(!forest)path(`M${x+110} ${318-h} l-50 ${h*.54} 31 ${-h*.23} 6 7 10 -17 15 3Z`,sun,.27);
    }
    for(let i=0;i<7;i++)hill(i*148-130,342,230,55+120*r(),mid,.54);
    fog(cx,284,465,95);
    const pine=(x,y,h,c=ink,a=1)=>{
      let d=`M${x-1} ${y}v${-h} `;
      for(let s of [-1,1]){
        d+=`M${x} ${y-h}`;
        for(let j=0;j<6;j++){
          let t=(j+2)/9;
          d+=`L${x+s*h*(t*.21+r()*.03)} ${y-h+t*h}l${-s*h*t*.13} -2 `;
        }
        d+=`L${x} ${y}Z`;
      }
      path(d,c,a);
    };
    if(forest){
      for(let i=0;i<110;i++)pine(r()*800,330+r()*30,40+r()*98,mid,.68);
      // Hanging leaves and the gnarled silhouette of the ancient tree.
      const tree=(x,y,k)=>{
        art+=`<g transform="translate(${x} ${y}) scale(${k} 1)">`;
        path('M-120 410 Q14 357 -5 264 Q-27 147 34 101 L101 48 L69 117 Q15 184 66 247 Q69 306 154 346 L96 340 L170 375 L78 361 L38 413Z');
        path('M11 210Q57 158 148 138L244 72L180 143L249 143L160 163Q70 169 40 262Z');
        path('M28 169L-56 67L-31 129L-89 67L-59 171L15 207Z');
        path('M64 330Q2 281 35 189Q21 264 64 330Z',mid,.8);
        for(let i=0;i<115;i++){
          const u=r()*310-75,v=118-r()*130+Math.sin(u*.03)*20;
          dot(u,v,15+r()*46,r()>.22?ink:mid,.78);
          if(i%2===0)path(`M${u} ${v}q${r()*12} 40 ${r()*9} ${r()*153+44}l4 -68V${v}Z`,ink,.74);
        }
        art+='</g>';
      };
      tree(22,0,1);tree(820,-35,-1);
      if(mode==='cave')for(let i=0;i<38;i++) path(`M${r()*800} 0l${r()*24} ${r()*215}l28 -240`);
    }else if(mode==='temple'){
      for(const [x,y,k] of [[662,222,.7],[97,157,1],[195,208,.8]]){
        art+=`<g transform="translate(${x} ${y}) scale(${k})">`;
        path('M-2 0V-72H2V0Z');
        for(let i=0;i<4;i++){
          const w=51+i*12, base=i*52;
          path(`M-32 ${base}h64v52h-64Z`);
          for(let j=-2;j<=2;j++)path(`M${10*j-2} ${base+21}h4v12h-4Z`,sun,.82);
          path(`M0 ${base-32}Q${w/2} ${base+5} ${w} ${base-5}l-18 20H${18-w}l-18 -20Q${-w/2} ${base+5} 0 ${base-32}Z`);
          path(`M${-w} ${base-4}q${w} 12 ${w*2} 0q${-w} 21 ${-w*2} 0`,sky,.7);
        }
        art+='</g>';
      }
    }else if(mode==='storm'){
      fog(175,135,190,150);
      path('M219 0L122 135L187 126L139 221L168 205L106 341L212 175L182 183L256 86L163 114Z',sun);
      path('M144 111L93 122L37 205L98 133L136 130ZM199 164L282 216L306 312L295 210Z',sun,.76);
      path('M684 36L619 118L655 109L564 243L687 92L631 104Z',sun,.57);
    }else if(mode==='sanctum'){
      for(let x=-40;x<800;x+=160){
        path(`M${x} 0h160v328h-17V201q0 -43 -63 -103q-63 60 -63 103v127H${x}Z`);
        path(`M${x-23} 190h46v17h-46Z`,mid);
      }
      for(let i=0;i<18;i++){
        const x=i<9?r()*180:620+r()*180,y=260+r()*60;
        fog(x,y-20,48,54);
        path(`M${x-6} ${y}h12v70h-12Z`,mid);
        path(`M${x} ${y-35}q15 22 0 32q-14 -10 0 -32Z`,sun);
      }
    }else if(mode==='city'){
      for(let i=0;i<41;i++){
        const x=r()*800, y=240+r()*72-Math.abs(x-400)*.35, w=19+r()*39;
        const c=i<25?mid:ink;
        path(`M${x} 356V${y}h${w}V356Z`,c);
        path(`M${x+5} ${y}v-54h-3v-8h14v8h-3v54Z`,c);
        for(let j=0;j<4;j++)path(`M${x+4+j*(w-8)/4} ${y+8}h4v14h-4Z`,sun,.25+r()*.65);
      }
      path('M0 138Q200 271 396 182Q617 282 800 121V132Q620 299 396 195Q200 280 0 152Z');
    }else if(mode==='arena'){
      for(let j=0;j<2;j++){
        art+=j?'<g transform="translate(800) scale(-1 1)">':'<g>';
        for(let i=0;i<14;i++){
          let x=30*i,y=113+130*(1-(x/430-1)**2),w=32;
          path(`M${x} ${y}l${w} 7v10l${-w} -7Z`,mid);
          for(let t=0;t<3;t++){
            const base=y+14+t*44;
            path(`M${x} ${base}l32 7v44l-6 -2v-21q-10 -20 -20 -4v21l-6 -1Z`,t===0?mid:ink,.95);
          }
          if(i%3===1){
            path(`M${x} ${y}v-78h3v78Z`);
            path(`M${x} ${y-76}q29 -9 51 5l-17 1 17 12q-16 -9 -51 -1Z`,'#b62735');
          }
        }
        path('M0 81L51 94V116L42 114V287L51 287V305L0 320Z');
        path('M0 280L70 318L295 348L150 375L0 362Z');
        art+='</g>';
      }
    }else if(mode==='harbor'){
      for(let i=0;i<35;i++){
        const x=r()*800,y=214+r()*68;
        path(`M${x} 330V${y}l19 -24 19 24v110Z`,mid,.82);
        for(let j=0;j<8;j++)path(`M${x+4+r()*27} ${y+r()*48}h3v6h-3Z`,sun,r()*.9);
      }
      const boat=(x,y,k)=>{
        art+=`<g transform="translate(${x} ${y}) scale(${k} ${Math.abs(k)})">`;
        path('M-99 -29Q1 -14 90 -33L68 0H-60ZM-4 -26V-198H2V-26ZM-91 -39L-12 -170V-46Z');
        path('M9 -167Q70 -122 48 -56L10 -48Z',ink,.87);
        path('M0 -197Q-34 -190 -48 -203L-40 -188L-57 -178L0 -178Z');
        path('M-11 -173L-12 -178L-113 -28ZM62 -32L6 -173L2 -176Z');
        art+='</g>';
      };
      boat(672,312,-.62);boat(751,343,-1.05);boat(109,347,1.38);boat(221,333,.66);
    }else if(mode==='camp'){
      const tower=(x,y,w,c)=>{
        path(`M${x} 375V${y}l${w*.2} 11 ${w*.22} -39 ${w*.32} 37 ${w*.26} -14V375Z`,c);
        for(let j=0;j<6;j++)path(`M${x+r()*w} ${y+21+r()*52}h2v8h-2z`,sun,r()*.65);
      };
      for(let i=0;i<25;i++)tower(395+r()*420,315-r()*100,15+r()*52,mid);
      for(let i=0;i<11;i++)tower(560+r()*224,295-r()*143,32+r()*20,ink);
      tower(677,133,51,ink);
      for(let x of [585,701,745,48,98]){
        const y=x===701?50:133+r()*48;
        path(`M${x} ${y}l-2 191h5Z`);
        path(`M${x} ${y+6}q-33 8 -66 -16l19 20 -19 7q35 1 66 16Z`,'#9e2632');
      }
      for(let i=0;i<40;i++){
        let x=r()*810,y=313+r()*60;
        path(`M${x} ${y}l41 -57 53 57Z`,ink,.84);
        path(`M${x+41} ${y-57}l-39 55 25 -4Z`,sky,.33);
      }
    }else{
      hill(394,402,470,332,mid);
      path('M452 353L629 70L608 191L569 250L592 235Z',sun,.47);
      for(let j=0;j<6;j++)hill(420+r()*310,392,126,80+r()*173,ink,.63);
      if(mode==='pillar')path('M589 218L634 37L676 207L632 348Z',ink);
    }
    path('M0 298 Q87 339 196 317L322 359L486 335L623 319L800 299V534H0Z',ink,.9);
    path('M84 343H706Q293 385 674 520H38Q570 394 84 343Z',sky,.32);
    for(let i=0;i<135;i++){
      const x=192+r()*381,y=345+r()*140;
      path(`M${x} ${y}h${r()*60}l-15 2Z`,sun,.05+r()*.18);
    }
    for(let i=0;i<90&&!['harbor','arena','city','sanctum'].includes(mode);i++){
      const edge=r()**2*295,x=r()>.5?edge:800-edge;
      pine(x,450+r()*95,(forest?135:73)+r()*155-edge*.25,ink,.94);
    }
    path('M0 0h800v520H0Z','url(#v)',.57);
    for(let i=0;i<150;i++)dot(r()*800,200+r()*320,.35+r()*2,sun,r()*.85);
    return 'url("data:image/svg+xml,'+encodeURIComponent(art.replace(/(\d+\.\d)\d+/g,'$1')+'</svg>')+'")';
  }
  return name => {
    if(!cache.has(name))cache.set(name,landscape(name));
    return cache.get(name);
  };
})();
