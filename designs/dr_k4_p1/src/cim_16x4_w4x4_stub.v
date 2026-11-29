// Black box: the macro comes from its LEF and Liberty (Die Studio CIM estimate).
(* blackbox *)
module cim_16x4_w4x4 (
  input wire clk,
  input wire rst,
  input wire start,
  input wire [15:0] x_bits,
  input wire w_en,
  input wire [3:0] w_addr,
  input wire [15:0] w_data,
  output wire [51:0] y,
  output wire valid
);
endmodule
