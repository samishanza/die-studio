// array4x4: output-stationary 4x4 systolic array of signed 8x8 MACs with 20-bit wrapping accumulators.
// Hand-written stand-in for the Phase 4 Amaranth generator. Row operands enter on the west edge and move east;
// column operands enter on the north edge and move south; every PE accumulates a_in * b_in each enabled cycle.
// One accumulator is read out at a time through `sel` (row-major index) to keep the pin count small.
module array4x4_pe (
    input  wire               clk, rst, en, clear,
    input  wire signed [7:0]  a_in, b_in,
    output reg  signed [7:0]  a_out, b_out,
    output reg  signed [19:0] acc
);
    wire signed [15:0] prod = a_in * b_in;
    always @(posedge clk) begin
        if (rst) begin
            a_out <= 8'sd0; b_out <= 8'sd0; acc <= 20'sd0;
        end else if (en) begin
            a_out <= a_in;
            b_out <= b_in;
            acc   <= clear ? 20'sd0 : acc + {{4{prod[15]}}, prod};
        end
    end
endmodule

module array4x4 (
    input  wire        clk, rst, en, clear,
    input  wire [31:0] a_west,   // a_west[8*i +: 8] feeds row i
    input  wire [31:0] b_north,  // b_north[8*j +: 8] feeds column j
    input  wire [3:0]  sel,      // which accumulator drives `acc_out`: 4*row + col
    output wire signed [19:0] acc_out
);
    wire signed [7:0]  a [0:3][0:4];
    wire signed [7:0]  b [0:4][0:3];
    wire signed [19:0] acc [0:15];

    genvar i, j;
    generate
        for (i = 0; i < 4; i = i + 1) begin : edge_in
            assign a[i][0] = a_west[8*i +: 8];
            assign b[0][i] = b_north[8*i +: 8];
        end
        for (i = 0; i < 4; i = i + 1) begin : row
            for (j = 0; j < 4; j = j + 1) begin : col
                array4x4_pe pe (
                    .clk(clk), .rst(rst), .en(en), .clear(clear),
                    .a_in(a[i][j]), .b_in(b[i][j]),
                    .a_out(a[i][j+1]), .b_out(b[i+1][j]),
                    .acc(acc[4*i + j])
                );
            end
        end
    endgenerate

    assign acc_out = acc[sel];
endmodule
