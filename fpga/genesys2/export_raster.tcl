# SPDX-License-Identifier: Apache-2.0
# Q-FPGA-10: Vivado's netlist of the rasterizer for scripts/netsim_raster.py.
#
#   vivado -mode batch -nojournal -source fpga/genesys2/export_raster.tcl -tclargs dcp <synth .dcp> <out dir>
#       the g2d_raster cell as synthesized inside a bitstream run
#       (<impl dir>/proj/g2d_chs.runs/synth_1/g2d_chs_top_xilinx.dcp). That run uses -flatten_hierarchy rebuilt, so
#       the cell's ports can differ from the RTL's; the block-RAM list is still exact.
#   vivado -mode batch -nojournal -source fpga/genesys2/export_raster.tcl -tclargs ooc <file list> <out dir> \
#     [<top> [<GENERIC>=<value> ...]]
#       g2d_raster synthesized alone, out of context, from the RTL file list (one path per line, Makefile
#       RTL_PKGS + RTL_SRCS), with the bitstream's synthesis options but -flatten_hierarchy none, so its ports are
#       the RTL's. Options of the strategy Flow_PerfOptimized_high as listed in UG901 (Vivado synthesis user guide);
#       check them against your synth_1 log (runme.log, synth_design command line). Optional: another top module
#       with parameters, e.g. `g2d_ram_1r1w WIDTH=202 DEPTH=512` (a single RAM, to check the simulation models).
#
# Writes <out>/g2d_raster_vivado.v (functional netlist), <out>/raster_brams.txt (configuration of every block RAM in
# the rasterizer) and <out>/raster_prims.txt (primitive types and counts).
set mode [lindex $argv 0]
set src  [lindex $argv 1]
set out  [lindex $argv 2]
set top  [expr {[llength $argv] > 3 ? [lindex $argv 3] : "g2d_raster"}]
set generics {}
foreach g [lrange $argv 4 end] { lappend generics -generic $g }
file mkdir $out
set part xc7k325tffg900-2

if {$mode eq "dcp"} {
    open_checkpoint $src
    set cells [get_cells -hierarchical -filter {ORIG_REF_NAME == g2d_raster || REF_NAME == g2d_raster}]
    if {[llength $cells] != 1} {
        puts "EXPORT_RASTER_ERROR expected one g2d_raster cell, found [llength $cells]: $cells"
        exit 1
    }
    set c [lindex $cells 0]
    set prims [get_cells -hierarchical -filter "NAME =~ $c/* && IS_PRIMITIVE"]
    write_verilog -mode funcsim -force -cell $c $out/g2d_raster_vivado.v
} elseif {$mode eq "ooc"} {
    set fh [open $src]
    set files [split [string trim [read $fh]] "\n"]
    close $fh
    read_verilog -sv $files
    synth_design -top $top {*}$generics -part $part -mode out_of_context -flatten_hierarchy none \
        -fanout_limit 400 -fsm_extraction one_hot -keep_equivalent_registers -resource_sharing off -no_lc \
        -shreg_min_size 5
    set c ""
    set prims [get_cells -hierarchical -filter {IS_PRIMITIVE}]
    write_verilog -mode funcsim -force $out/${top}_vivado.v
} else {
    puts "EXPORT_RASTER_ERROR first argument: dcp or ooc"
    exit 1
}
puts "EXPORT_RASTER $mode: [llength $prims] primitives"

# primitive types and counts
array set n {}
foreach p $prims { set r [get_property REF_NAME $p]; if {[info exists n($r)]} { incr n($r) } else { set n($r) 1 } }
set fh [open $out/raster_prims.txt w]
foreach r [lsort [array names n]] { puts $fh [format "%8d  %s" $n($r) $r] }
close $fh

# block-RAM configuration
set props {RAM_MODE READ_WIDTH_A READ_WIDTH_B WRITE_WIDTH_A WRITE_WIDTH_B WRITE_MODE_A WRITE_MODE_B DOA_REG DOB_REG \
           RAM_EXTENSION_A RAM_EXTENSION_B EN_ECC_READ EN_ECC_WRITE}
set fh [open $out/raster_brams.txt w]
foreach b [lsort [get_cells -quiet $prims -filter {REF_NAME =~ RAMB*}]] {
    set line "$b  [get_property REF_NAME $b]"
    foreach p $props { if {![catch {get_property $p $b} v] && $v ne ""} { append line "  $p=$v" } }
    puts $fh $line
}
close $fh
puts "EXPORT_RASTER_DONE $out/<top>_vivado.v $out/raster_brams.txt $out/raster_prims.txt"
