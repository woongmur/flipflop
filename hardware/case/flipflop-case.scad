// ============================================================
//  FLIPFLOP handheld case  —  parametric, landscape (M5shark-style)
//  Left: screen window   Right: 6-button D-pad
//  Units: mm.  Values marked TBD must be confirmed against the
//  real parts before printing (board, screen glass, button caps).
//
//  Render/export a single part with -D part="...":
//     part = "assembly" | "exploded" | "bottom" | "top"
// ============================================================
$fn = 64;
part = "assembly";

/* ---------------- parameters ---------------- */
wall      = 2.4;     // side-wall thickness
floor_t   = 2.0;     // bottom floor thickness
lid_t     = 2.2;     // top lid thickness
corner_r  = 6;       // outer corner radius
depth     = 28;      // bottom-shell internal depth — roomy (board+screen+18650) TBD
lip_h     = 6;       // lid lip that nests into the shell
gap       = 0.35;    // print clearance

// Orange Pi Zero 2W board footprint (TBD ~30 x 65)
board_w   = 30;
board_l   = 65;
standoff_h= 4;
standoff_d= 5.5;
screw_d   = 2.4;     // M2.5 self-tapping

// Screen: 3.5" HDMI LCD (TBD) — window = active glass, module = PCB outline
screen_w     = 73;   // active glass width  (the window)
screen_h     = 49;   // active glass height (the window)
screen_mod_w = 86;   // module/PCB outline — this sizes the internal bay
screen_mod_h = 56;
win_inset = 2;       // window opening is this much smaller than glass (bezel lip)

// Buttons: 12 mm tactile caps
btn_d     = 12;
btn_gap   = 16;      // D-pad centre-to-centre
btn_play  = 0.6;     // hole clearance around cap

// layout
gap_mid   = 12;      // space between screen zone and button zone

/* ---------------- derived ---------------- */
zone_screen_w = screen_mod_w + 6;                 // room for the whole module, not just glass
zone_btn_w    = btn_gap*2 + btn_d + 14;
inner_w = zone_screen_w + gap_mid + zone_btn_w;
inner_h = max(screen_mod_h, btn_gap*2 + btn_d) + 16;
outer_w = inner_w + 2*wall;
outer_h = inner_h + 2*wall;

screen_cx = -inner_w/2 + zone_screen_w/2;
btn_cx    =  inner_w/2 - zone_btn_w/2;

boss_d   = screw_d + 3.2;

// 6 buttons: plus-shaped D-pad + centre OK + BACK on a corner
buttons = [
  [btn_cx,           btn_gap, "UP"],
  [btn_cx,          -btn_gap, "DOWN"],
  [btn_cx-btn_gap,   0,       "LEFT"],
  [btn_cx+btn_gap,   0,       "RIGHT"],
  [btn_cx,           0,       "OK"],
  [btn_cx+btn_gap,   btn_gap, "BACK"],
];

// corner screw positions (inset from the rounded corners)
function corners() = [ for(sx=[-1,1], sy=[-1,1])
                        [ sx*(inner_w/2 - corner_r + 1), sy*(inner_h/2 - corner_r + 1) ] ];

/* ---------------- helpers ---------------- */
module rbox(w,d,h,r){
  hull() for(x=[-1,1], y=[-1,1])
    translate([x*(w/2-r), y*(d/2-r), 0]) cylinder(r=r, h=h);
}

/* ---------------- bottom shell ---------------- */
module io_cuts(){
  // generic I/O slot row on the bottom long wall (adjust to where the
  // Pi's USB-C / micro-SD sit once board placement is confirmed) — TBD
  for(dx=[-16,0,16])
    translate([screen_cx+dx, -outer_h/2, floor_t+5])
      rotate([90,0,0]) translate([0,0,-wall-1])
        linear_extrude(wall+2) offset(1.2) square([9,4], center=true);
}

module board_standoffs(){
  // Pi standoffs in the screen zone (board length along X) — TBD spacing
  for(sx=[-1,1], sy=[-1,1])
    translate([screen_cx + sx*(board_l/2-3), sy*(board_w/2-3), floor_t])
      difference(){
        cylinder(d=standoff_d, h=standoff_h);
        translate([0,0,-0.1]) cylinder(d=screw_d-0.4, h=standoff_h+0.2);
      }
}

module battery_bay(){
  // reserved seat for an 18650 holder (cell laid along X) — glue holder here.
  // centred so the 69 mm frame stays inside the side walls.
  translate([0, -inner_h/2 + 13, floor_t])
    difference(){ rbox(69,20,4.5,2.5); translate([0,0,-0.1]) rbox(65,16,5,2); }
}

module screw_bosses(){
  for(p=corners())
    translate([p[0],p[1],floor_t]) difference(){
      cylinder(d=boss_d, h=depth-floor_t);
      translate([0,0,2]) cylinder(d=screw_d, h=depth);
    }
}

module bottom_shell(){
  difference(){
    rbox(outer_w, outer_h, depth, corner_r);
    translate([0,0,floor_t])
      rbox(outer_w-2*wall, outer_h-2*wall, depth, corner_r-wall+0.01);
    io_cuts();
  }
  board_standoffs();
  battery_bay();
  screw_bosses();
}

/* ---------------- top shell (lid) ---------------- */
module screen_window(){
  // through opening + a shallow bezel recess on the outer face
  translate([screen_cx,0,-0.1])
    linear_extrude(lid_t+0.2)
      offset(2) square([screen_w-2*win_inset, screen_h-2*win_inset], center=true);
  translate([screen_cx,0,lid_t-0.8])
    linear_extrude(1.0)
      offset(2) square([screen_w+1, screen_h+1], center=true);
}

module button_holes(){
  for(b=buttons)
    translate([b[0], b[1], -0.1]) cylinder(d=btn_d+btn_play, h=lid_t+0.2);
}

module screw_holes(){
  for(p=corners())
    translate([p[0],p[1],-0.1]) cylinder(d=screw_d+0.5, h=lid_t+0.2);
}

module logo(){
  translate([screen_cx, screen_h/2+5, lid_t-0.6])
    linear_extrude(0.8) text("FLIPFLOP", size=6, halign="center",
                             valign="center", font="DejaVu Sans:style=Bold");
}

module lip(){
  translate([0,0,-lip_h])
    difference(){
      rbox(outer_w-2*wall-gap, outer_h-2*wall-gap, lip_h, corner_r-wall);
      translate([0,0,-0.1]) rbox(outer_w-2*wall-gap-2.4, outer_h-2*wall-gap-2.4,
                                 lip_h+0.2, corner_r-wall-1.2);
    }
}

module top_shell(){
  difference(){
    union(){ rbox(outer_w, outer_h, lid_t, corner_r); lip(); }
    screen_window();
    button_holes();
    screw_holes();
    logo();
  }
}

/* ---------------- output ---------------- */
module dpad_ring(){
  // subtle raised ring around the D-pad on the lid (cosmetic)
  translate([btn_cx,0,lid_t])
    difference(){ cylinder(d=btn_gap*2+btn_d+10, h=1.4);
                  translate([0,0,-0.1]) cylinder(d=btn_gap*2+btn_d+4, h=1.6); }
}

// preview look (does not affect the printed part — choose the filament to match).
// tint: "teal" | "smoke" | "amber" | "purple".  alpha: 1 solid, ~0.4 translucent.
tint  = "smoke";
alpha = 0.45;
shell_col = tint=="smoke"  ? [0.17,0.20,0.24] :
            tint=="amber"  ? [0.52,0.36,0.10] :
            tint=="purple" ? [0.28,0.16,0.42] : [0.07,0.42,0.38];   // teal
lid_col   = tint=="smoke"  ? [0.28,0.32,0.37] :
            tint=="amber"  ? [0.68,0.50,0.16] :
            tint=="purple" ? [0.40,0.26,0.56] : [0.12,0.56,0.50];

if (part == "assembly") {
  color(concat(shell_col,[alpha])) bottom_shell();
  color(concat(lid_col,[alpha])) translate([0,0,depth]) top_shell();
} else if (part == "exploded") {
  color(concat(shell_col,[alpha])) bottom_shell();
  color(concat(lid_col,[alpha])) translate([0,0,depth+26]) top_shell();
} else if (part == "bottom") {
  bottom_shell();
} else if (part == "top") {
  translate([0,0,depth]) top_shell();
}
