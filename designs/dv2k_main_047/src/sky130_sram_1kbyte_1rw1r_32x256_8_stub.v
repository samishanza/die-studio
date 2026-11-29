// Synthesis black box for sky130_sram_1kbyte_1rw1r_32x256_8 (ports from macros/vlsida/sky130_sram_1kbyte_1rw1r_32x256_8/sky130_sram_1kbyte_1rw1r_32x256_8.v; power pins are global-connected).
(* blackbox *)
module sky130_sram_1kbyte_1rw1r_32x256_8 (clk0, csb0, web0, wmask0, addr0, din0, dout0, clk1, csb1, addr1, dout1);
  input clk0; input csb0; input web0; input [3:0] wmask0; input [7:0] addr0; input [31:0] din0; output [31:0] dout0;
  input clk1; input csb1; input [7:0] addr1; output [31:0] dout1;
endmodule
