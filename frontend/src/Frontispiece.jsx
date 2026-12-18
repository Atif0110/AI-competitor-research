import React from 'react';

// The two sides of the valley share a spine with the pages below.
function Pages({ right }) {
  const leaves = Array.from({ length: 21 }, (_, i) => {
    const d = 3.8 * i;
    return <path key={i} d={`M0 0 Q${36 + d} ${-138 + d} ${198 + d} ${-125 + d * 1.62} Q${94 + d} ${-111 + d * 1.31} 0 0Z`} />;
  });
  return (
    <g transform={`translate(320 393) scale(${right ? 1 : -1} 1)`} fill="#fcfbf5" stroke="#114c43" strokeWidth="1.4">
      <path fill="#103e36" d="M0 0C63-55 145-69 289-3L282 10Q135-43 0 12Z" />
      {leaves.reverse()}
    </g>
  );
}

function Fir({ x, y, height }) {
  return (
    <path transform={`translate(${x} ${y}) scale(${height / 100})`}
      d="M-2 3L-2-16L-22-11L-14-21L-20-19L-9-36L-18-31L-10-44L-15-42L-7-57L-12-55L-5-70L-9-67L-3-82L0-100L5-76L9-69L5-71L13-54L7-57L14-44L10-46L18-30L9-36L21-18L15-21L23-11L2-16L2 3Z" />
  );
}

function Pines({ start, end, base, slope, scale }) {
  return Array.from({ length: Math.ceil((end - start) / 4) }, (_, i) => {
    const x = start + 4 * i;
    const variance = (Math.sin(i * 41) + Math.cos(i * 31)) * .2;
    return <Fir key={i} x={x} y={base + slope * (x - start) + 3 * Math.sin(i)}
      height={scale * (.52 + variance) + 9} />;
  });
}

export default React.memo(function Frontispiece() {
  return (
    <svg className="frontispiece" viewBox="0 0 640 440" fill="none" aria-hidden="true">
      <defs>
        <pattern id="etch" patternUnits="userSpaceOnUse" width="4" height="5" patternTransform="rotate(29)">
          <path d="M0 0V5" stroke="#155650" strokeWidth="1.6"/>
        </pattern>
        <pattern id="water" patternUnits="userSpaceOnUse" width="43" height="7">
          <path d="M0 0H25M30 0H43M11 4H41" stroke="#34776c" strokeWidth=".9"/>
        </pattern>
        <linearGradient id="amber" x2="0" y2="1">
          <stop stopColor="#f27741"/><stop offset="1" stopColor="#ffc27d"/>
        </linearGradient>
        <clipPath id="sky"><circle cx="320" cy="214" r="184"/></clipPath>
      </defs>
      <g stroke="#94b3a8" strokeWidth=".9">
        <circle cx="320" cy="214" r="201" strokeDasharray="2 5"/>
        <circle cx="320" cy="214" r="184"/>
        <path d="M64 214H576M320 3V331" strokeDasharray="3 6"/>
        <path d="M96 127h14m-7-7v14M510 78h16m-8-8v16M553 187h12m-6-6v12M314 13h12"/>
      </g>
      <g clipPath="url(#sky)">
        <circle cx="320" cy="214" r="184" fill="#eef3e8"/>
        {Array.from({length: 56}, (_,i) => <path key={i} transform={`rotate(${i * 3.4 - 94} 320 185)`} d="M320 95V-16" stroke="#c1d5c8" strokeWidth=".85"/>)}
        <circle cx="320" cy="185" r="84" fill="url(#amber)"/>
        <path d="M132 224l77-65 42 45 39-26 21 24 26-21 30 19 52-66 96 76v121H125Z" fill="#aac8b6"/>
        <path d="M154 206l55-47 3 15 8 11-13-7-18 16 5-12ZM256 207l34-29-7 23 1-10ZM367 200l52-66 42 44-30-18 1 13-13-14-12 16 3-16Z" fill="#fdfbf2"/>
        <path d="M104 203l68-35 44 40 32-12 68 33 38-14 32-27 15 10 49-48 80 74v81H122Z" fill="#6f9d8c"/>
        <path d="M316 229l38-14 32-27 15 10 49-48 80 74v50H316Z" fill="url(#etch)"/>
        <path d="M119 233H530V390H119Z" fill="#faf8e7"/>
        <path d="M119 233H530V390H119Z" fill="url(#water)"/>
        {Array.from({length: 23}, (_,i) => <path key={i} d={`M${293 + 9 * Math.cos(i * 7)} ${235 + i * 3.3}h${43 + 14 * Math.cos(i * 3)}`} stroke="#f8ba74" strokeWidth="2.4"/>)}
      </g>
      <g fill="#397969">
        <path d="M118 192L291 253L138 264ZM345 251L512 192V279Z"/>
        <Pines start={132} end={284} base={194} slope={.35} scale={21}/>
        <Pines start={370} end={505} base={245} slope={-.34} scale={31}/>
      </g>
      <g fill="#125548">
        <path d="M97 229L308 283L154 306ZM338 274L543 219L480 318Z"/>
        <Pines start={115} end={279} base={230} slope={.27} scale={46}/>
        <Pines start={365} end={529} base={264} slope={-.25} scale={52}/>
      </g>
      <g fill="#103e36">
        <path d="M79 261Q244 238 320 345Q385 253 565 257L509 349L320 392L141 349Z"/>
        <Fir x={105} y={270} height={97}/><Fir x={135} y={271} height={139}/>
        <Fir x={166} y={274} height={93}/><Fir x={186} y={277} height={65}/>
        <Fir x={461} y={281} height={89}/><Fir x={498} y={274} height={132}/>
        <Fir x={524} y={271} height={88}/><Fir x={549} y={270} height={60}/>
        <Pines start={94} end={238} base={261} slope={.16} scale={45}/>
        <Pines start={413} end={545} base={288} slope={-.16} scale={49}/>
      </g>
      <Pages/><Pages right/>
      <path fill="#de6638" d="M169 325L203 332L181 394L170 379L149 383Z"/>
      <g stroke="#173f37" strokeWidth="2.3" strokeLinecap="round">
        <path d="M201 111q10-2 16 6q4-12 17-16M246 80q7 0 11 6q4-8 13-9M252 124q6 0 10 6q2-7 9-10"/>
      </g>
      <g fill="#e47441"><circle cx="120" cy="215" r="4"/><circle cx="440" cy="53" r="4"/></g>
    </svg>
  );
});
