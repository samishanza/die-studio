// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("ws16x16.vcd");
    $dumpvars(0, ws16x16);
  end
endmodule
