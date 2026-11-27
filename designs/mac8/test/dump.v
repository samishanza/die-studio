// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("mac8.vcd");
    $dumpvars(0, mac8);
  end
endmodule
