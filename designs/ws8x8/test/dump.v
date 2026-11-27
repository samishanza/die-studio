// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("ws8x8.vcd");
    $dumpvars(0, ws8x8);
  end
endmodule
