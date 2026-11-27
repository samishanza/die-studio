// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("ws3x3.vcd");
    $dumpvars(0, ws3x3);
  end
endmodule
