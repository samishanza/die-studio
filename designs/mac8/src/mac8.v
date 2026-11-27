// mac8: signed 8x8 multiply-accumulate with a 20-bit wrapping accumulator.
// One cycle per MAC. `clear` has priority over `en`. Synchronous active-high reset.
module mac8 (
    input  wire               clk,
    input  wire               rst,
    input  wire               en,
    input  wire               clear,
    input  wire signed [7:0]  a,
    input  wire signed [7:0]  b,
    output reg  signed [19:0] acc
);
    wire signed [15:0] prod = a * b;

    always @(posedge clk) begin
        if (rst || clear)
            acc <= 20'sd0;
        else if (en)
            acc <= acc + {{4{prod[15]}}, prod};
    end
endmodule
