// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("ws4x4.vcd");
    $dumpvars(0, ws4x4);
  end
endmodule
