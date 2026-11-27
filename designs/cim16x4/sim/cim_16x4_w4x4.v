// Behavioural model of cim_16x4_w4x4 for simulation; matches backend/cim/model.py bit_serial().
// Weights: write w_data (C x W bits) into row w_addr when w_en. Compute: pulse start, then present input bit t of
// every x on x_bits for 4 cycles (LSB first); valid rises with y ready.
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
  reg [3:0] wmem [0:15][0:3];
  reg [12:0] acc [0:3];
  reg [2:0] t;
  reg busy, done;
  integer r, c, b;
  reg [12:0] partial;
  always @(posedge clk) begin
    if (rst) begin busy <= 0; done <= 0; t <= 0; for (c = 0; c < 4; c = c + 1) acc[c] <= 0; end
    else begin
      if (w_en) for (c = 0; c < 4; c = c + 1) wmem[w_addr][c] <= w_data[c*4 +: 4];
      if (start) begin busy <= 1; done <= 0; t <= 0; for (c = 0; c < 4; c = c + 1) acc[c] <= 0; end
      else if (busy) begin
        for (c = 0; c < 4; c = c + 1) begin
          partial = 0;
          for (b = 0; b < 4; b = b + 1)
            for (r = 0; r < 16; r = r + 1)
              partial = partial + ((x_bits[r] & wmem[r][c][b]) << b);
          acc[c] <= acc[c] + (partial << t);
        end
        t <= t + 1;
        if (t == 3) begin busy <= 0; done <= 1; end
      end
    end
  end
  genvar g;
  generate for (g = 0; g < 4; g = g + 1) begin : out
    assign y[g*13 +: 13] = acc[g];
  end endgenerate
  assign valid = done;
endmodule
